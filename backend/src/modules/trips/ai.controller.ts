import {
  Body,
  Controller,
  Get,
  Param,
  Query,
  ParseUUIDPipe,
  Post,
  UseGuards,
} from '@nestjs/common';
import { JwtAuthGuard } from '../auth/guards/jwt-auth.guard';
import { CurrentUser } from '../auth/decorators/current-user.decorator';
import { AiService } from './ai.service';
import { PlanInput, ApplyInput, PlaceSearchInput } from './ai.dto';

@UseGuards(JwtAuthGuard)
@Controller('trips')
export class AiController {
  constructor(private readonly ai: AiService) {}
  @Get('ai/places')
  places(@Query() query: PlaceSearchInput) {
    return this.ai.places(query.q);
  }
  @Get('ai/capabilities')
  capabilities() {
    return this.ai.capabilities();
  }
  @Post('ai/preview')
  preview(@CurrentUser('id') id: string, @Body() input: PlanInput) {
    return this.ai.preview(id, input);
  }
  @Post('ai/apply')
  apply(@CurrentUser('id') id: string, @Body() input: ApplyInput) {
    return this.ai.apply(id, input.draftId);
  }
  @Get(':id/ai')
  history(
    @CurrentUser('id') user: string,
    @Param('id', ParseUUIDPipe) id: string,
  ) {
    return this.ai.history(user, id);
  }
}
