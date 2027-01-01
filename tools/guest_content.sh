#!/bin/bash
# Runs once inside the builder VM (see prepare_image.py). It adds what exercises need but the
# distribution does not ship ready-made:
#
#   /opt/repos/base, /opt/repos/apps   unmodified, signed distribution packages
#   /opt/repos/stockroom               small packages written here, signed with a key made here
#   /opt/repos/flatpak                 a Flatpak repository with a tiny runtime and two applications
#   /opt/packages                      single package files, for installing from the local file system
#
# Nothing from Red Hat is included, and the private signing key never leaves the builder.
set -Eeuo pipefail
trap 'echo "RHCSA-PREP-FAIL content line $LINENO: $BASH_COMMAND"' ERR
repos=/opt/repos packages=/opt/packages work=$(mktemp -d)
mkdir -p $repos/{base,apps,stockroom} $packages
read -ra options <<< "${DNF_OPTIONS:-}"

# --- distribution packages -----------------------------------------------------
dnf -y "${options[@]}" install rpm-build rpm-sign
dnf -y "${options[@]}" download --resolve --arch x86_64,noarch --destdir $repos/base \
  tree tmux zsh dos2unix words zip unzip bc units
dnf -y "${options[@]}" download --resolve --arch x86_64,noarch --destdir $repos/apps \
  wget telnet lynx sysstat ksh nginx vsftpd
cp /etc/pki/rpm-gpg/RPM-GPG-KEY-"$(. /etc/os-release; echo "$ID")"* $repos/RPM-GPG-KEY-distribution 2>/dev/null ||
  cat /etc/pki/rpm-gpg/RPM-GPG-KEY-* > $repos/RPM-GPG-KEY-distribution

# --- packages of our own -------------------------------------------------------
export GNUPGHOME=$work/gnupg
mkdir -m 700 "$GNUPGHOME"
gpg --batch --quiet --passphrase '' --quick-gen-key 'RHCSA Lab Packages <packages@lab.example>' rsa3072 sign never
gpg --armor --export packages@lab.example > $repos/RPM-GPG-KEY-lab

build() { rpmbuild -bb --quiet --define "_topdir $work/rpm" --define "ver $2" "$work/$1.spec"; }

cat > "$work/stockroom.spec" <<'SPEC'
Name: stockroom
Version: %{ver}
Release: 1
Summary: A very small inventory tool for lab exercises
License: MIT
BuildArch: noarch
%description
Keeps a list of items in a text file. Written for the RHCSA Mastery Lab.
%install
mkdir -p %{buildroot}/usr/bin %{buildroot}/etc %{buildroot}/usr/share/doc/stockroom %{buildroot}/usr/share/man/man1
cat > %{buildroot}/usr/bin/stockroom <<'TOOL'
#!/usr/bin/bash
# stockroom: list what is in the store
[ -r /etc/stockroom.conf ] && . /etc/stockroom.conf
case "${1:-}" in
  --version) echo "stockroom %{ver}" ;;
  list) cat "${STORE:-/var/lib/stockroom.list}" 2>/dev/null || echo "the store is empty" ;;
  *) echo "usage: stockroom list | --version" >&2; exit 2 ;;
esac
TOOL
echo 'STORE=/var/lib/stockroom.list' > %{buildroot}/etc/stockroom.conf
cat > %{buildroot}/usr/share/doc/stockroom/README <<'DOC'
stockroom %{ver}

The store file is set by STORE in /etc/stockroom.conf. One item per line.
DOC
cat > %{buildroot}/usr/share/man/man1/stockroom.1 <<'MAN'
.TH STOCKROOM 1
.SH NAME
stockroom \- list what is in the store
.SH SYNOPSIS
.B stockroom
list | \-\-version
.SH FILES
.I /etc/stockroom.conf
sets STORE, the file that holds the list.
MAN
%files
%attr(0755,root,root) /usr/bin/stockroom
%config(noreplace) /etc/stockroom.conf
%doc /usr/share/doc/stockroom/README
/usr/share/man/man1/stockroom.1*
SPEC
build stockroom 1.0
build stockroom 1.2

cat > "$work/stockroom-reports.spec" <<'SPEC'
Name: stockroom-reports
Version: %{ver}
Release: 1
Summary: Reports for stockroom
License: MIT
BuildArch: noarch
Requires: stockroom >= 1.2
%description
Counts what stockroom lists. Needs version 1.2 or later of stockroom.
%install
mkdir -p %{buildroot}/usr/bin
printf '#!/usr/bin/bash\nstockroom list | wc -l\n' > %{buildroot}/usr/bin/stockroom-report
%files
%attr(0755,root,root) /usr/bin/stockroom-report
SPEC
build stockroom-reports 1.2

cat > "$work/stockroom-legacy.spec" <<'SPEC'
Name: stockroom-legacy
Version: %{ver}
Release: 1
Summary: The old reporting tool, replaced by stockroom-reports
License: MIT
BuildArch: noarch
Conflicts: stockroom-reports
%description
Cannot be installed together with stockroom-reports.
%install
mkdir -p %{buildroot}/usr/bin
printf '#!/usr/bin/bash\necho "the old report"\n' > %{buildroot}/usr/bin/stockroom-old
%files
%attr(0755,root,root) /usr/bin/stockroom-old
SPEC
build stockroom-legacy 0.9

find "$work/rpm/RPMS" -name '*.rpm' -exec rpmsign --define "_gpg_name packages@lab.example" --addsign {} +
find "$work/rpm/RPMS" -name '*.rpm' -exec cp -t $repos/stockroom {} +
cp $repos/stockroom/stockroom-1.2-1.noarch.rpm $repos/stockroom/stockroom-reports-1.2-1.noarch.rpm $packages/
cp $repos/base/tree-*.rpm $packages/
for name in base apps stockroom; do createrepo_c -q $repos/$name; done

# --- Flatpak -------------------------------------------------------------------
platform=org.rhcsalab.Platform arch=$(uname -m)
runtime=$work/runtime
mkdir -p "$runtime"/{files,usr/bin,usr/lib64}
for tool in bash cat date ls; do
  cp /usr/bin/$tool "$runtime/usr/bin/"
  ldd /usr/bin/$tool | grep -o '/lib64/[^ ]*' | xargs -I{} cp -Ln {} "$runtime/usr/lib64/" || true
done
ln -s bash "$runtime/usr/bin/sh"
printf '[Runtime]\nname=%s\nruntime=%s/%s/10\nsdk=%s/%s/10\n' $platform $platform "$arch" $platform "$arch" \
  > "$runtime/metadata"
sign=(--gpg-sign=packages@lab.example "--gpg-homedir=$GNUPGHOME")
flatpak build-export --runtime --disable-sandbox --no-update-summary "${sign[@]}" $repos/flatpak "$runtime" 10
application() {
  local id=org.rhcsalab.$1 command=$2 text=$3 directory=$work/$1
  mkdir -p "$directory"/{files/bin,export}
  printf '#!/bin/sh\n%s\n' "$text" > "$directory/files/bin/$command"
  chmod 755 "$directory/files/bin/$command"
  printf '[Application]\nname=%s\nruntime=%s/%s/10\nsdk=%s/%s/10\ncommand=%s\n' \
    "$id" $platform "$arch" $platform "$arch" "$command" > "$directory/metadata"
  flatpak build-export --disable-sandbox --no-update-summary "${sign[@]}" $repos/flatpak "$directory" stable
}
application Almanac almanac 'echo "Today is $(date +%A)."'
application Abacus abacus 'echo $(( $1 + $2 ))'
flatpak build-update-repo --title="RHCSA Lab applications" "${sign[@]}" $repos/flatpak
key=$(gpg --export packages@lab.example | base64 -w0)
for place in "lab-local file://$repos/flatpak" "lab http://support.lab.example/repos/flatpak"; do
  read -r name url <<< "$place"
  printf '[Flatpak Repo]\nTitle=RHCSA Lab applications\nUrl=%s\nGPGKey=%s\n' "$url" "$key" > $repos/"$name".flatpakrepo
done
chmod -R a+rX $repos $packages
restorecon -RF /opt

# --- the machine itself --------------------------------------------------------
# The browser terminal is the serial console, so the boot menu has to be visible there.
sed -i -e '/^GRUB_TIMEOUT=/d' -e '/^GRUB_TERMINAL/d' -e '/^GRUB_SERIAL/d' /etc/default/grub
cat >> /etc/default/grub <<'GRUB'
GRUB_TIMEOUT=5
GRUB_TERMINAL="serial console"
GRUB_SERIAL_COMMAND="serial --speed=115200 --unit=0 --word=8 --parity=no --stop=1"
GRUB
grub2-editenv - unset menu_auto_hide
grub2-mkconfig -o /boot/grub2/grub.cfg
# Lab machines have no network beyond the lab, so the distribution's own repositories are switched off.
sed -i 's/^enabled *= *1/enabled=0/' /etc/yum.repos.d/*.repo
systemctl disable dnf-makecache.timer fwupd-refresh.timer 2>/dev/null || true
dnf -y remove rpm-build rpm-sign
rm -rf "$work"
mandb -q
echo RHCSA-CONTENT-OK
