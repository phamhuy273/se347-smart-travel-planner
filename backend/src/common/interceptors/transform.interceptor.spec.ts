import { ExecutionContextHost } from '@nestjs/core/helpers/execution-context-host';
import { firstValueFrom, of } from 'rxjs';
import { describe, expect, it } from 'vitest';
import { RealtimeController } from '../../modules/realtime/realtime.controller';
import { RealtimeService } from '../../modules/realtime/realtime.service';
import { TransformInterceptor } from './transform.interceptor';

function context(handler: Function) {
  return new ExecutionContextHost([{}, { statusCode: 200 }], RealtimeController, handler);
}

describe('TransformInterceptor', () => {
  const interceptor = new TransformInterceptor();
  const streams = new RealtimeService();

  it('delivers trip updates directly to EventSource', async () => {
    const event = firstValueFrom(interceptor.intercept(
      context(RealtimeController.prototype.streamTripUpdates),
      { handle: () => streams.getTripStream('trip') },
    ));
    streams.emitTripUpdate('trip', { action: 'place_created', ts: 1 });
    expect(await event).toEqual({
      data: { type: 'trip_update', tripId: 'trip', action: 'place_created', ts: 1 },
    });
  });

  it('delivers notifications directly to EventSource', async () => {
    const event = firstValueFrom(interceptor.intercept(
      context(RealtimeController.prototype.streamNotifications),
      { handle: () => streams.getUserStream('user') },
    ));
    streams.emitUserNotification('user', { id: 3 });
    expect(await event).toEqual({
      data: { type: 'notification', notification: { id: 3 }, ts: expect.any(Number) },
    });
  });

  it('still wraps ordinary JSON responses with a data field', async () => {
    const result = interceptor.intercept(context(() => {}), { handle: () => of({ data: 7 }) });
    expect(await firstValueFrom(result)).toEqual({
      statusCode: 200, message: 'Success', data: { data: 7 },
    });
  });
});
