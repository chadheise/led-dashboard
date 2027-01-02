import { useEffect, useState } from "react";
import { C, F, btn } from "../theme";

interface SystemStatus {
  available: boolean;
  instance_id: string;
  commit: { hash: string; time: string } | null;
  state: "idle" | "updating" | "rebooting";
  error: string | null;
}

const POLL_MS = 2000;

/** Settings button that pulls the latest code and reboots the device. */
export default function UpdateDevice() {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [requestError, setRequestError] = useState<string | null>(null);

  useEffect(() => {
    fetch("/api/system/status")
      .then((r) => (r.ok ? r.json() : null))
      .then(setStatus)
      .catch(() => {});
  }, []);

  const busy = status !== null && status.state !== "idle";
  const instanceId = status?.instance_id;

  // Follow the update through the reboot. Requests fail while the device is
  // down; a new instance_id means it is back, so reload to pick up the new UI.
  useEffect(() => {
    if (!busy) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const r = await fetch("/api/system/status", { signal: AbortSignal.timeout(5000) });
        if (r.ok) {
          const next: SystemStatus = await r.json();
          if (cancelled) return;
          if (next.instance_id !== instanceId) {
            window.location.reload();
            return;
          }
          setStatus(next);
        }
      } catch {
        // Device is rebooting; keep polling.
      }
      if (!cancelled) timer = setTimeout(poll, POLL_MS);
    };
    timer = setTimeout(poll, POLL_MS);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [busy, instanceId]);

  const start = async () => {
    setConfirming(false);
    setRequestError(null);
    try {
      const r = await fetch("/api/system/update", { method: "POST" });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      setStatus(await r.json());
    } catch (e) {
      setRequestError(`Could not start the update: ${e instanceof Error ? e.message : e}`);
    }
  };

  const error = busy ? null : requestError ?? status?.error;
  const disabled = !status?.available || busy;

  let message = "Downloads the latest code from GitHub and reboots the device. The display and this page will be offline for a few minutes.";
  if (status && !status.available) message = "Only available when running on the LED display hardware.";
  else if (status?.state === "updating") message = "Downloading the latest code...";
  else if (status?.state === "rebooting") message = "Rebooting. This can take a few minutes; the page will reload when the device is back.";

  return (
    <div style={{ fontFamily: F.family, fontSize: F.size.sm, color: C.textMuted, lineHeight: 1.6 }}>
      {status?.commit && (
        <p style={{ margin: "0 0 4px" }}>
          Last update:{" "}
          <span style={{ color: C.textSecondary }}>
            {new Date(status.commit.time).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}
            {" "}({status.commit.hash})
          </span>
        </p>
      )}
      <p role="status" style={{ margin: "0 0 10px" }}>{message}</p>
      {confirming ? (
        <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 10 }}>
          <span style={{ color: C.textPrimary }}>Update and reboot now?</span>
          <button style={btn("danger")} onClick={start}>REBOOT</button>
          <button style={btn()} onClick={() => setConfirming(false)}>CANCEL</button>
        </div>
      ) : (
        <button
          style={{ ...btn(), ...(disabled ? { opacity: 0.5, cursor: "default" } : {}) }}
          disabled={disabled}
          onClick={() => setConfirming(true)}
        >
          {busy ? "UPDATING..." : "UPDATE & REBOOT"}
        </button>
      )}
      {error && (
        <pre role="alert" style={{ color: C.negative, fontFamily: F.family, whiteSpace: "pre-wrap", overflowWrap: "anywhere", margin: "10px 0 0" }}>
          {error}
        </pre>
      )}
    </div>
  );
}
