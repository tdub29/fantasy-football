// Runs the live matchup Monte Carlo off the main thread so tab switches never wait on it.
importScripts('live-watch.js?v=20261220-live');
self.onmessage = e => {
  const { key, snap, opts } = e.data || {};
  try {
    self.postMessage({ key, result: self.LiveWatch.simulate(snap, opts) });
  } catch (err) {
    self.postMessage({ key, error: String(err && err.message || err) });
  }
};
