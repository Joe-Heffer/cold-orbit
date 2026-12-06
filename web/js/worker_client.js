// Pyodide worker bridge: typed RPC calls off the main thread.

export function initWorker({ onProgress = () => {}, onFatal = () => {} } = {}) {
  const worker = new Worker(new URL("../worker.js", import.meta.url));
  const pending = new Map();
  let nextId = 1;
  let readyRes, readyRej;
  const ready = new Promise((res, rej) => { readyRes = res; readyRej = rej; });

  worker.onmessage = ({ data }) => {
    if (data.progress) {
      onProgress(data.progress);
    } else if (data.ready) {
      readyRes(data.maps);
    } else if (data.fatal) {
      onFatal(data.fatal);
      readyRej(new Error(data.fatal));
    } else if (pending.has(data.id)) {
      const { res, rej } = pending.get(data.id);
      pending.delete(data.id);
      data.error ? rej(new Error(data.error)) : res(data.result);
    }
  };
  worker.onerror = (ev) => {
    const msg = ev.message || "worker failed to start";
    onFatal(msg);
    readyRej(new Error(msg));
  };

  function call(fn, ...args) {
    return new Promise((res, rej) => {
      const id = nextId++;
      pending.set(id, { res, rej });
      worker.postMessage({ id, fn, args });
    });
  }
  const callJson = async (fn, ...args) => JSON.parse(await call(fn, ...args));
  return { ready, call, callJson };
}
