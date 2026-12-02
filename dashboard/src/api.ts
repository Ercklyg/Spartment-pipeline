const TTL = 60_000;
type Entry = { data: any; expires: number };
const aborted = () => new DOMException('Request superseded', 'AbortError');

function withSignal<T>(promise: Promise<T>, signal?: AbortSignal): Promise<T> {
  if (!signal) return promise;
  if (signal.aborted) return Promise.reject(aborted());
  return new Promise((resolve, reject) => {
    const cancel = () => reject(aborted());
    signal.addEventListener('abort', cancel, { once: true });
    promise.then(resolve, reject).finally(() => signal.removeEventListener('abort', cancel));
  });
}

export class ApiClient {
  private cache = new Map<string, Entry>();
  private pending = new Map<string, Promise<any>>();
  private generation = 0;
  private batch = '';
  private checkedAt = -Infinity;
  private fetcher: typeof fetch;
  private clock: () => number;
  private onBatchChange: () => void;

  constructor(fetcher: typeof fetch = fetch, clock: () => number = Date.now, onBatchChange: () => void = () => {}) {
    this.fetcher = fetcher.bind(globalThis);
    this.clock = clock;
    this.onBatchChange = onBatchChange;
  }

  peek(path: string) {
    const entry = this.cache.get(path);
    if (!entry || this.clock() >= entry.expires || this.clock() - this.checkedAt >= TTL) return undefined;
    this.cache.delete(path);
    this.cache.set(path, entry);
    return entry.data;
  }

  private invalidate() {
    this.generation++;
    this.cache.clear();
    this.pending.clear();
    this.checkedAt = -Infinity;
  }

  async refresh(signal?: AbortSignal) {
    this.invalidate();
    return this.request('snapshot?refresh=true', signal, true, false);
  }

  async request(path: string, signal?: AbortSignal, force = false, notify = true): Promise<any> {
    if (signal?.aborted) throw aborted();
    const isSnapshot = path.split('?')[0] === 'snapshot';
    const key = isSnapshot ? 'snapshot' : path;
    // All response lifetimes share the last publication check, so visiting a new
    // filter cannot keep an old batch alive indefinitely.
    if (!isSnapshot && this.clock() - this.checkedAt >= TTL) await this.request('snapshot', signal);
    if (!force) {
      const cached = this.peek(key);
      if (cached !== undefined) return cached;
    }
    const pendingKey = `${this.generation}:${path}`;
    let promise = this.pending.get(pendingKey);
    if (!promise) {
      const generation = this.generation;
      promise = (async () => {
        const res = await this.fetcher('/api/' + path);
        const data = await res.json();
        if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'These filters could not be applied. Please check the dates and try again.');
        if (generation !== this.generation) throw aborted();
        const nextBatch = data.snapshot?.batch_id || '';
        const changed = !!this.batch && !!nextBatch && this.batch !== nextBatch;
        if (changed) this.invalidate();
        if (nextBatch) this.batch = nextBatch;
        if (isSnapshot) this.checkedAt = this.clock();
        this.cache.delete(key);
        this.cache.set(key, { data, expires: this.clock() + TTL });
        while (this.cache.size > 50) this.cache.delete(this.cache.keys().next().value!);
        if (changed && notify) this.onBatchChange();
        return data;
      })();
      this.pending.set(pendingKey, promise);
      // Observe both outcomes; a rejected request never enters the response cache.
      promise.then(() => this.pending.delete(pendingKey), () => this.pending.delete(pendingKey));
    }
    return withSignal(promise, signal);
  }
}

export const apiClient = new ApiClient(fetch, Date.now, () => {
  if (typeof window !== 'undefined') window.dispatchEvent(new Event('warehouse-batch-changed'));
});
