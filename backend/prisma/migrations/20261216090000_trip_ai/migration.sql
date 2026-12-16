CREATE TABLE "trip_ai_plans" (
 "trip_id" UUID PRIMARY KEY REFERENCES "trips"("id") ON DELETE CASCADE ON UPDATE CASCADE,
 "draft_id" UUID NOT NULL UNIQUE,
 "series_id" UUID NOT NULL,
 "request" JSONB NOT NULL,
 "summary" JSONB NOT NULL,
 "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX "trip_ai_plans_series_id_idx" ON "trip_ai_plans"("series_id");
