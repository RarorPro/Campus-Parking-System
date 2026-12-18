"use strict";

// Ask before actions that cannot be undone.
document.addEventListener("submit", (event) => {
  const question = event.target.dataset.confirm;
  if (question && !window.confirm(question)) {
    event.preventDefault();
  }
});

// Live availability: refresh the zone cards every 3 seconds (FR8 allows 5).
const REFRESH_MS = 3000;
const board = document.querySelector("[data-live]");

async function refreshZones() {
  const errorNotice = document.querySelector("[data-live-error]");
  try {
    const response = await fetch(board.dataset.live);
    if (!response.ok) {
      throw new Error(`Status ${response.status}`);
    }
    const zones = await response.json();
    for (const [zoneId, zone] of Object.entries(zones)) {
      const card = board.querySelector(`[data-zone="${zoneId}"]`);
      if (card) {
        card.querySelector("[data-free]").textContent = zone.free;
        card.querySelector("[data-occupied]").textContent = zone.occupied;
        card.querySelector("[data-percent]").value = zone.percent;
        card.classList.toggle("zone-full", zone.free === 0);
      }
    }
    errorNotice?.setAttribute("hidden", "");
  } catch {
    errorNotice?.removeAttribute("hidden");
  }
}

if (board) {
  setInterval(refreshZones, REFRESH_MS);
}
