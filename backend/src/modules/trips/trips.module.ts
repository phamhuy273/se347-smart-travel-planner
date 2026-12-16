import { UnsplashService } from './unsplash.service';
import { Module } from '@nestjs/common';
import { AuthModule } from '../auth/auth.module';
import { TripsController } from './trips.controller';
import { TripsService } from './trips.service';

import { AiController } from './ai.controller';
import { AiService } from './ai.service';

@Module({
  imports: [AuthModule],
  controllers: [AiController, TripsController],
  providers: [TripsService, AiService, UnsplashService],
  exports: [TripsService],
})
export class TripsModule {}
