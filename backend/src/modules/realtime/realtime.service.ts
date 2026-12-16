import { Injectable, MessageEvent } from '@nestjs/common';
import { Observable, Subject, finalize, interval, map, merge } from 'rxjs';

@Injectable()
export class RealtimeService {
  private readonly tripStreams = new Map<string, Subject<MessageEvent>>();
  private readonly userStreams = new Map<string, Subject<MessageEvent>>();

  private getOrCreateSubject(
    mapRef: Map<string, Subject<MessageEvent>>,
    key: string,
  ): Subject<MessageEvent> {
    let subject = mapRef.get(key);
    if (!subject) {
      subject = new Subject<MessageEvent>();
      mapRef.set(key, subject);
    }
    return subject;
  }

  private createKeepAliveStream(
    mapRef: Map<string, Subject<MessageEvent>>,
    key: string,
  ): Observable<MessageEvent> {
    const subject = this.getOrCreateSubject(mapRef, key);
    const heartbeat$ = interval(25000).pipe(
      map(
        (): MessageEvent => ({
          data: { type: 'ping', ts: Date.now() },
        }),
      ),
    );

    return merge(subject.asObservable(), heartbeat$).pipe(
      finalize(() => {
        const current = mapRef.get(key);
        if (current && !current.observed) {
          current.complete();
          mapRef.delete(key);
        }
      }),
    );
  }

  getTripStream(tripId: string): Observable<MessageEvent> {
    return this.createKeepAliveStream(this.tripStreams, tripId);
  }

  emitTripUpdate(
    tripId: string,
    event: { action: string; actorId?: string; ts?: number },
  ): void {
    const subject = this.tripStreams.get(tripId);
    if (!subject) return;
    subject.next({
      data: {
        type: 'trip_update',
        tripId,
        action: event.action,
        actorId: event.actorId,
        ts: event.ts ?? Date.now(),
      },
    });
  }

  getUserStream(userId: string): Observable<MessageEvent> {
    return this.createKeepAliveStream(this.userStreams, userId);
  }

  emitUserNotification(userId: string, notification: unknown): void {
    const subject = this.userStreams.get(userId);
    if (!subject) return;
    subject.next({
      data: {
        type: 'notification',
        notification,
        ts: Date.now(),
      },
    });
  }
}
