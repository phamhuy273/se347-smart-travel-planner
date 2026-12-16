import {
  ExceptionFilter,
  Catch,
  ArgumentsHost,
  HttpException,
  HttpStatus,
  Logger,
} from '@nestjs/common';
import { Request, Response } from 'express';
import { STATUS_CODES } from 'node:http';

@Catch()
export class AllExceptionsFilter implements ExceptionFilter {
  private readonly logger = new Logger(AllExceptionsFilter.name);

  catch(exception: unknown, host: ArgumentsHost) {
    const ctx = host.switchToHttp();
    const response = ctx.getResponse<Response>();
    const request = ctx.getRequest<Request>();

    const status =
      exception instanceof HttpException
        ? exception.getStatus()
        : HttpStatus.INTERNAL_SERVER_ERROR;

    const exceptionResponse =
      exception instanceof HttpException ? exception.getResponse() : null;

    let message = 'Internal server error';
    if (typeof exceptionResponse === 'object' && exceptionResponse !== null) {
      message = (exceptionResponse as any).message || message;
    } else if (typeof exceptionResponse === 'string') {
      message = exceptionResponse;
    } else if (exception instanceof Error) {
      message = exception.message;
    }

    // Accept URLs carry a credential. Drop the token, query and exception details.
    const invitePath = request.path.replace(
      /(\/invites\/)(?:[A-Za-z0-9_-]{43,64}(?=\/|$)|[^/]+(?=\/accept(?:\/|$)))/i,
      '$1[redacted]',
    );
    let path = request.path;
    if (invitePath !== request.path) {
      path = invitePath;
      message = STATUS_CODES[status] || 'Request failed';
    }

    this.logger.error(
      `[${request.method}] ${path} - Status: ${status} - Message: ${JSON.stringify(message)}`,
    );

    response.status(status).json({
      ...(typeof exceptionResponse === 'object' &&
      exceptionResponse &&
      'code' in exceptionResponse &&
      exceptionResponse.code === 'LOCATION_AMBIGUOUS'
        ? {
            code: exceptionResponse.code,
            field: Reflect.get(exceptionResponse, 'field'),
            suggestions: Reflect.get(exceptionResponse, 'suggestions'),
          }
        : {}),
      statusCode: status,
      message,
      timestamp: new Date().toISOString(),
      path,
    });
  }
}
