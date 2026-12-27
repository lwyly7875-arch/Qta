-- Quran TikTok Agent - PostgreSQL / Supabase schema
-- Run this file once in Supabase SQL Editor (or psql) before first backend start.
-- IDs are UUIDs, all tables have created_at / updated_at.

create extension if not exists pgcrypto;

create table if not exists users (
  id uuid primary key default gen_random_uuid(),
  email varchar(320) not null unique,
  password_hash varchar(512) not null,
  full_name varchar(160) not null default '',
  role varchar(20) not null default 'admin' check (role in ('admin','editor','viewer')),
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists settings (
  id uuid primary key default gen_random_uuid(),
  key varchar(120) not null unique,
  value jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists reciters (
  id uuid primary key default gen_random_uuid(),
  name_ar varchar(160) not null,
  name_en varchar(160) not null default '',
  slug varchar(120) not null unique,
  audio_source varchar(40),
  source_edition varchar(120),
  priority integer not null default 0,
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists content_sources (
  id uuid primary key default gen_random_uuid(),
  name varchar(160) not null,
  provider varchar(80) not null unique,
  base_url varchar(500) not null default '',
  is_enabled boolean not null default true,
  description text not null default '',
  details jsonb not null default '{}'::jsonb,
  last_checked_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists discovered_videos (
  id uuid primary key default gen_random_uuid(),
  reciter_id uuid references reciters(id) on delete set null,
  reciter_name varchar(160) not null,
  provider varchar(60) not null,
  provider_video_id varchar(255) not null,
  fingerprint varchar(64) not null unique,
  source_url varchar(1000) not null,
  source_api_url varchar(1000) not null default '',
  source_account_name varchar(200),
  source_account_handle varchar(160),
  source_account_verified boolean not null default false,
  surah_number integer not null check (surah_number between 1 and 114),
  surah_name varchar(160) not null,
  ayah_from integer not null check (ayah_from >= 1),
  ayah_to integer not null check (ayah_to >= ayah_from),
  ayah_text text not null,
  text_edition varchar(60) not null default 'quran-uthmani',
  audio_urls jsonb not null default '[]'::jsonb,
  ayah_durations jsonb not null default '[]'::jsonb,
  duration_seconds double precision not null check (duration_seconds > 0),
  audio_quality_score double precision not null default 0,
  video_quality_score double precision,
  source_quality_note varchar(300) not null default '',
  source_status varchar(30) not null default 'available',
  rights_status varchar(30) not null default 'needs_permission' check (rights_status in ('allowed','needs_permission','not_allowed','unknown')),
  duplicate_of_id uuid,
  status varchar(30) not null default 'discovered',
  rejection_reason text,
  is_demo boolean not null default false,
  ai_score double precision,
  ai_summary text,
  ai_metadata jsonb not null default '{}'::jsonb,
  discovered_at timestamptz not null default now(),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists ix_discovered_videos_reciter ON discovered_videos(reciter_id);
create index if not exists ix_discovered_videos_surah ON discovered_videos(surah_number);
create index if not exists ix_discovered_videos_rights ON discovered_videos(rights_status);
create index if not exists ix_discovered_videos_status ON discovered_videos(status);

create table if not exists usage_permissions (
  id uuid primary key default gen_random_uuid(),
  discovered_video_id uuid not null references discovered_videos(id) on delete cascade,
  status varchar(30) not null check (status in ('allowed','needs_permission','not_allowed','unknown')),
  rights_holder_name varchar(200) not null default '',
  obtained_at date,
  license_type varchar(120) not null default '',
  evidence_url varchar(1000) not null default '',
  notes text not null default '',
  verified_by uuid references users(id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists ix_usage_permissions_video ON usage_permissions(discovered_video_id);

create table if not exists selected_clips (
  id uuid primary key default gen_random_uuid(),
  discovered_video_id uuid not null unique references discovered_videos(id) on delete cascade,
  status varchar(30) not null default 'selected',
  score double precision not null default 0,
  rationale text not null default '',
  ayah_from integer not null,
  ayah_to integer not null,
  duration_seconds double precision not null,
  ai_review jsonb not null default '{}'::jsonb,
  created_by uuid references users(id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists processed_videos (
  id uuid primary key default gen_random_uuid(),
  selected_clip_id uuid not null references selected_clips(id) on delete cascade,
  status varchar(30) not null default 'queued',
  attempt_count integer not null default 0,
  max_attempts integer not null default 2,
  output_key varchar(500),
  thumbnail_key varchar(500),
  storage_provider varchar(30) not null default 'local',
  file_size_bytes integer,
  duration_seconds double precision,
  width integer,
  height integer,
  video_codec varchar(30),
  audio_codec varchar(30),
  video_bitrate integer,
  audio_bitrate integer,
  quality_score double precision,
  error_message text,
  processing_meta jsonb not null default '{}'::jsonb,
  started_at timestamptz,
  finished_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists ix_processed_videos_clip ON processed_videos(selected_clip_id);
create index if not exists ix_processed_videos_status ON processed_videos(status);

create table if not exists scheduled_posts (
  id uuid primary key default gen_random_uuid(),
  processed_video_id uuid not null references processed_videos(id) on delete cascade,
  scheduled_for timestamptz not null,
  timezone varchar(60) not null default 'Asia/Riyadh',
  status varchar(30) not null default 'awaiting_approval',
  caption text not null default '',
  privacy_level varchar(40) not null default 'SELF_ONLY',
  approval_required boolean not null default true,
  approved_at timestamptz,
  approved_by uuid references users(id) on delete set null,
  publish_attempts integer not null default 0,
  last_error text,
  idempotency_key varchar(120) not null unique,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists ix_scheduled_posts_video ON scheduled_posts(processed_video_id);
create index if not exists ix_scheduled_posts_due ON scheduled_posts(scheduled_for, status);

create table if not exists published_posts (
  id uuid primary key default gen_random_uuid(),
  scheduled_post_id uuid not null references scheduled_posts(id) on delete cascade,
  platform varchar(30) not null default 'tiktok',
  external_publish_id varchar(120),
  external_post_id varchar(120),
  status varchar(30) not null default 'initiated',
  permalink varchar(500),
  response jsonb not null default '{}'::jsonb,
  published_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists ix_published_posts_scheduled ON published_posts(scheduled_post_id);

create table if not exists agent_logs (
  id uuid primary key default gen_random_uuid(),
  level varchar(20) not null default 'info',
  category varchar(40) not null,
  action varchar(120) not null,
  message text not null,
  entity_type varchar(60),
  entity_id uuid,
  details jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists ix_agent_logs_category ON agent_logs(category);
create index if not exists ix_agent_logs_created ON agent_logs(created_at desc);

create table if not exists error_logs (
  id uuid primary key default gen_random_uuid(),
  stage varchar(60) not null,
  code varchar(80) not null,
  message text not null,
  entity_type varchar(60),
  entity_id uuid,
  details jsonb not null default '{}'::jsonb,
  resolved_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists ix_error_logs_stage ON error_logs(stage);
create index if not exists ix_error_logs_created ON error_logs(created_at desc);

create table if not exists tiktok_connections (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null unique references users(id) on delete cascade,
  open_id varchar(160) not null,
  display_name varchar(200) not null default '',
  avatar_url varchar(500) not null default '',
  scope varchar(500) not null default '',
  access_token_encrypted text not null,
  refresh_token_encrypted text not null,
  access_expires_at timestamptz not null,
  refresh_expires_at timestamptz not null,
  connected_at timestamptz not null default now(),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- Security: the browser never uses Supabase anon access directly.
-- The FastAPI backend connects with its own PostgreSQL role and enforces auth/roles.
alter table users enable row level security;
alter table settings enable row level security;
alter table reciters enable row level security;
alter table content_sources enable row level security;
alter table discovered_videos enable row level security;
alter table usage_permissions enable row level security;
alter table selected_clips enable row level security;
alter table processed_videos enable row level security;
alter table scheduled_posts enable row level security;
alter table published_posts enable row level security;
alter table agent_logs enable row level security;
alter table error_logs enable row level security;
alter table tiktok_connections enable row level security;

do $$
declare t text;
begin
  foreach t in array array[
    'users','settings','reciters','content_sources','discovered_videos','usage_permissions',
    'selected_clips','processed_videos','scheduled_posts','published_posts','agent_logs',
    'error_logs','tiktok_connections'
  ] loop
    execute format('revoke all on table %I from anon, authenticated', t);
  end loop;
end $$;
