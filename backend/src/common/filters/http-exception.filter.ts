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
    }

    // Accept URLs carry a credential. Drop the token, query and exception details.
    const invitePath = request.path.replace(
      /(\/invites\/)(?:[A-Za-z0-9_-]{43}(?=\/|$)|[^/]+(?=\/accept(?:\/|$)))/i,
      '$1[redacted]',
    );
    let path = request.url;
    if (invitePath !== request.path) {
      path = invitePath;
      message = STATUS_CODES[status] || 'Request failed';
    }

    // Chi tiết lỗi ngoài dự kiến chỉ ghi vào log, không trả cho client
    this.logger.error(
      `[${request.method}] ${path} - Status: ${status} - Message: ${JSON.stringify(message)}`,
      exception instanceof HttpException || invitePath !== request.path
        ? undefined
        : (exception as Error)?.stack ?? String(exception),
    );

    response.status(status).json({
      statusCode: status,
      message,
      timestamp: new Date().toISOString(),
      path,
    });
  }
}
