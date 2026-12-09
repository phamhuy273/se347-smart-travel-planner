import { Module } from '@nestjs/common';
import { AuthModule } from '../auth/auth.module';
import { ExploreController, TripSocialController } from './explore.controller';
import { ExploreService } from './explore.service';

@Module({
  imports: [AuthModule],
  controllers: [ExploreController, TripSocialController],
  providers: [ExploreService],
})
export class ExploreModule {}
