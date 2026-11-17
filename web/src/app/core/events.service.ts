import { Injectable, OnDestroy } from '@angular/core';
import { Subject } from 'rxjs';
import { API_BASE } from './api-base';
import { AuthService } from './auth.service';

export interface SeqcartoEvent {
  entityType: string;
  event: string;
  payload: Record<string, unknown>;
}

/** One shared SSE connection to GET /events, reconnecting with a fixed
 * delay on drop (a dev-reload, a proxy hiccup) rather than giving up --
 * there's no backend fan-out to worry about, just one browser tab. */
@Injectable({ providedIn: 'root' })
export class EventsService implements OnDestroy {
  private readonly subject = new Subject<SeqcartoEvent>();
  readonly events$ = this.subject.asObservable();

  private source: EventSource | null = null;
  private retryHandle: ReturnType<typeof setTimeout> | null = null;

  constructor(private readonly auth: AuthService) {
    this.connect();
  }

  private connect(): void {
    const token = this.auth.token();
    if (!token) {
      this.retryHandle = setTimeout(() => this.connect(), 2000);
      return;
    }

    const source = new EventSource(`${API_BASE}/events?token=${encodeURIComponent(token)}`);
    source.onmessage = (message) => {
      try {
        this.subject.next(JSON.parse(message.data));
      } catch {
        // Comment/keepalive frames (": connected") have no data to parse.
      }
    };
    source.onerror = () => {
      source.close();
      this.retryHandle = setTimeout(() => this.connect(), 2000);
    };
    this.source = source;
  }

  ngOnDestroy(): void {
    this.source?.close();
    if (this.retryHandle) {
      clearTimeout(this.retryHandle);
    }
  }
}
