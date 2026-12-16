import { Module } from '@nestjs/common';
import { PrismaModule } from '../../prisma/prisma.module';
import { AuthModule } from '../auth/auth.module';
import { PlacesModule } from '../places/places.module';
import { InvitesController } from './invites.controller';
import { InvitesService } from './invites.service';
import { MembersController } from './members.controller';
import { MembersService } from './members.service';

import { CollabController } from './collab.controller';
import { CollabService } from './collab.service';

@Module({
  imports: [PrismaModule, AuthModule, PlacesModule],
  controllers: [CollabController, MembersController, InvitesController],
  providers: [CollabService, MembersService, InvitesService],
})
export class CollabModule {}
