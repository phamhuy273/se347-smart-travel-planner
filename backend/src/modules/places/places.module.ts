import { WorkspaceRoleGuard } from './guards/workspace-role.guard';
import { AuthModule } from '../auth/auth.module';
import { Module } from '@nestjs/common';
import { JwtModule } from '@nestjs/jwt';
import { PrismaModule } from '../../prisma/prisma.module';
import { PlacesController } from './places.controller';
import { PlacesService } from './places.service';
import { TripRoleGuard } from './guards/trip-role.guard';

@Module({
  imports: [
    PrismaModule, AuthModule,
    JwtModule.register({}),
  ],
  controllers: [PlacesController],
  providers: [PlacesService, TripRoleGuard, WorkspaceRoleGuard],
  exports: [PlacesService, TripRoleGuard, WorkspaceRoleGuard, JwtModule],
})
export class PlacesModule {}
