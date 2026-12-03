import { Module } from '@nestjs/common';
import { AuthModule } from '../auth/auth.module';
import { PrismaModule } from '../../prisma/prisma.module';
import { PlacesController } from './places.controller';
import { PlacesService } from './places.service';
import { TripRoleGuard } from './guards/trip-role.guard';

@Module({
  imports: [PrismaModule, AuthModule],
  controllers: [PlacesController],
  providers: [PlacesService, TripRoleGuard],
  exports: [PlacesService, TripRoleGuard],
})
export class PlacesModule {}
