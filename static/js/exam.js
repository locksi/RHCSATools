"use strict";
(() => {
  const clock = document.getElementById("exam-clock");
  if (!clock) return;
  let left = Number(clock.dataset.seconds);
  const show = () => {
    const h = Math.floor(left / 3600), m = Math.floor(left / 60) % 60, s = left % 60;
    clock.textContent = `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  };
  // The server's clock decides; this one is only a display, corrected every half minute.
  const ask = async () => {
    const response = await fetch(clock.dataset.url, { headers: { Accept: "application/json" } });
    if (!response.ok) return;
    const data = await response.json();
    left = data.seconds_left;
    show();
    if (data.expired) window.location.reload();
  };
  show();
  setInterval(() => {
    if (left > 0) { left -= 1; show(); if (left === 0) ask(); }
  }, 1000);
  setInterval(ask, 30000);
})();
