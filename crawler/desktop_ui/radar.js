(() => {
  const canvas = document.getElementById("radar");
  const hud = document.getElementById("hud");
  const meterSweep = document.getElementById("meterSweep");
  const meterRpm = document.getElementById("meterRpm");
  if (!canvas) return;

  const ctx = canvas.getContext("2d");
  const blips = [];
  let running = false;
  let phase = "idle";
  let angle = 0;
  let last = performance.now();
  let rpm = 0;
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function hash(value) {
    let h = 2166136261;
    const text = String(value || "");
    for (let i = 0; i < text.length; i += 1) {
      h ^= text.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return h >>> 0;
  }

  function boxSize() {
    const wrap = canvas.parentElement;
    return Math.max(96, Math.min(wrap?.clientWidth || 156, wrap?.clientHeight || 156));
  }

  function resize() {
    const size = boxSize();
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.max(1, Math.floor(size * dpr));
    canvas.height = Math.max(1, Math.floor(size * dpr));
    canvas.style.width = `${size}px`;
    canvas.style.height = `${size}px`;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  function colorFor(kind) {
    if (kind === "listing") return "#ff7a3d";
    if (kind === "page") {
      return document.documentElement.dataset.theme === "light" ? "#2a2722" : "#f3f1eb";
    }
    if (kind === "error") return "#ff5c5c";
    return "#5dcaa5";
  }

  function addBlip(kind, key) {
    const seed = hash(`${kind}:${key}`);
    const radius = 0.28 + ((seed % 62) / 100);
    const theta = ((seed >> 8) % 360) * (Math.PI / 180);
    blips.push({
      kind,
      key,
      radius,
      theta,
      born: performance.now(),
      color: colorFor(kind),
    });
    if (blips.length > 80) blips.shift();
  }

  function drawGrid(cx, cy, r) {
    ctx.save();
    ctx.strokeStyle =
      document.documentElement.dataset.theme === "light"
        ? "rgba(31, 77, 60, 0.32)"
        : "rgba(93, 202, 165, 0.18)";
    ctx.lineWidth = 1;
    for (let i = 1; i <= 4; i += 1) {
      ctx.beginPath();
      ctx.arc(cx, cy, (r * i) / 4, 0, Math.PI * 2);
      ctx.stroke();
    }
    ctx.beginPath();
    ctx.moveTo(cx - r, cy);
    ctx.lineTo(cx + r, cy);
    ctx.moveTo(cx, cy - r);
    ctx.lineTo(cx, cy + r);
    ctx.stroke();
    ctx.restore();
  }

  function drawSweep(cx, cy, r) {
    const sweep = running ? angle : 0.4;
    const span = running ? 0.72 : 0.18;
    const gradient = ctx.createRadialGradient(cx, cy, 4, cx, cy, r);
    gradient.addColorStop(0, running ? "rgba(255,122,61,0.42)" : "rgba(93,202,165,0.12)");
    gradient.addColorStop(1, "rgba(255,122,61,0)");
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.arc(cx, cy, r, sweep - span, sweep);
    ctx.closePath();
    ctx.fillStyle = gradient;
    ctx.fill();
    ctx.strokeStyle = running ? "rgba(255,122,61,0.9)" : "rgba(93,202,165,0.35)";
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.lineTo(cx + Math.cos(sweep) * r, cy + Math.sin(sweep) * r);
    ctx.stroke();
    ctx.restore();
  }

  function drawBlips(cx, cy, r, now) {
    for (const blip of blips) {
      const x = cx + Math.cos(blip.theta) * blip.radius * r;
      const y = cy + Math.sin(blip.theta) * blip.radius * r;
      const age = (now - blip.born) / 1000;
      const pulse = 0.55 + 0.45 * Math.sin(age * 6);
      ctx.beginPath();
      ctx.fillStyle = blip.color;
      ctx.globalAlpha = running ? 0.35 + 0.65 * pulse : 0.55;
      ctx.arc(x, y, blip.kind === "listing" ? 3.4 : 2.4, 0, Math.PI * 2);
      ctx.fill();
      ctx.globalAlpha = 1;
    }
  }

  function frame(now) {
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    const size = boxSize();
    const cx = size / 2;
    const cy = size / 2;
    const r = size * 0.46;
    ctx.clearRect(0, 0, size, size);
    ctx.fillStyle = document.documentElement.dataset.theme === "light" ? "#e7efe9" : "#0c1210";
    ctx.beginPath();
    ctx.arc(cx, cy, r + 6, 0, Math.PI * 2);
    ctx.fill();
    drawGrid(cx, cy, r);
    const speed = running ? (phase === "crawl" ? 2.4 : phase === "map" ? 1.8 : 1.35) : 0;
    if (!reduced) angle = (angle + speed * dt) % (Math.PI * 2);
    rpm = Math.round(speed * 60);
    drawSweep(cx, cy, r);
    drawBlips(cx, cy, r, now);
    meterSweep.textContent = `${Math.round((angle * 180) / Math.PI)}°`;
    meterRpm.textContent = String(rpm);
    requestAnimationFrame(frame);
  }

  window.UltraRadar = {
    reset() {
      blips.length = 0;
    },
    setState(nextPhase, isRunning) {
      phase = nextPhase || "idle";
      running = Boolean(isRunning);
      hud.dataset.state = running ? "running" : phase;
    },
    addBlip,
  };

  window.addEventListener("resize", resize);
  resize();
  requestAnimationFrame(frame);
})();
