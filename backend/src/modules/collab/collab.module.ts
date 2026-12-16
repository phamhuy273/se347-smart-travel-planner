import { Module } from '@nestjs/common';
import { PrismaModule } from '../../prisma/prisma.module';
import { AuthModule } from '../auth/auth.module';
import { PlacesModule } from '../places/places.module';
import { CollabController } from './collab.controller';
import { CollabService } from './collab.service';

@Module({
  imports: [PrismaModule, AuthModule, PlacesModule],
  controllers: [CollabController],
  providers: [CollabService],
  exports: [CollabService],
})
export class CollabModule {}
