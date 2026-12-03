create table if not exists public.documents (
    id uuid primary key default gen_random_uuid(),
    owner_id uuid not null references public.profiles(id) on delete cascade,
    name text not null,
    mime_type text not null,
    file_size bigint not null check (file_size >= 0),
    file_hash text not null,
    storage_key text not null,
    status text not null default 'uploaded'
        check (status in ('uploaded', 'processing', 'ready', 'failed')),
    page_count integer not null default 0 check (page_count >= 0),
    error_message text,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    unique (owner_id, file_hash)
);

create table if not exists public.document_chunks (
    id uuid primary key default gen_random_uuid(),
    document_id uuid not null references public.documents(id) on delete cascade,
    chunk_index integer not null check (chunk_index >= 0),
    content text not null,
    page_number integer,
    token_count integer not null default 0 check (token_count >= 0),
    created_at timestamptz not null default now(),
    unique (document_id, chunk_index)
);

create table if not exists public.conversations (
    id uuid primary key default gen_random_uuid(),
    owner_id uuid not null references public.profiles(id) on delete cascade,
    title text not null default 'New conversation',
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create table if not exists public.messages (
    id uuid primary key default gen_random_uuid(),
    conversation_id uuid not null references public.conversations(id) on delete cascade,
    role text not null check (role in ('user', 'assistant', 'system')),
    content text not null,
    model text,
    token_usage integer,
    latency_ms integer,
    created_at timestamptz not null default now()
);

create table if not exists public.citations (
    id uuid primary key default gen_random_uuid(),
    message_id uuid not null references public.messages(id) on delete cascade,
    document_id uuid not null references public.documents(id) on delete cascade,
    document_name text not null,
    chunk_id uuid not null references public.document_chunks(id) on delete cascade,
    page_number integer,
    excerpt text not null,
    confidence double precision not null default 0,
    created_at timestamptz not null default now()
);

create table if not exists public.feedback (
    id uuid primary key default gen_random_uuid(),
    message_id uuid not null references public.messages(id) on delete cascade,
    user_id uuid not null references public.profiles(id) on delete cascade,
    rating text not null check (rating in ('positive', 'negative')),
    comment text,
    created_at timestamptz not null default now(),
    unique (message_id, user_id)
);

create index if not exists documents_owner_created_idx
    on public.documents (owner_id, created_at desc);
create index if not exists chunks_document_idx
    on public.document_chunks (document_id, chunk_index);
create index if not exists conversations_owner_updated_idx
    on public.conversations (owner_id, updated_at desc);
create index if not exists messages_conversation_created_idx
    on public.messages (conversation_id, created_at);
create index if not exists citations_message_idx
    on public.citations (message_id);
create index if not exists feedback_user_idx
    on public.feedback (user_id);

create or replace function public.set_updated_at()
returns trigger
language plpgsql
as $$
begin
    new.updated_at = now();
    return new;
end;
$$;

drop trigger if exists documents_set_updated_at on public.documents;
create trigger documents_set_updated_at
    before update on public.documents
    for each row execute function public.set_updated_at();

drop trigger if exists conversations_set_updated_at on public.conversations;
create trigger conversations_set_updated_at
    before update on public.conversations
    for each row execute function public.set_updated_at();

alter table public.documents enable row level security;
alter table public.document_chunks enable row level security;
alter table public.conversations enable row level security;
alter table public.messages enable row level security;
alter table public.citations enable row level security;
alter table public.feedback enable row level security;

grant select, insert, update, delete on public.documents to authenticated;
grant select, insert, delete on public.document_chunks to authenticated;
grant select, insert, update, delete on public.conversations to authenticated;
grant select, insert on public.messages to authenticated;
grant select, insert on public.citations to authenticated;
grant select, insert, update, delete on public.feedback to authenticated;
grant usage on schema public to authenticated;

drop policy if exists documents_owner_select on public.documents;
create policy documents_owner_select on public.documents
    for select to authenticated using (owner_id = (select auth.uid()));
drop policy if exists documents_owner_insert on public.documents;
create policy documents_owner_insert on public.documents
    for insert to authenticated with check (owner_id = (select auth.uid()));
drop policy if exists documents_owner_update on public.documents;
create policy documents_owner_update on public.documents
    for update to authenticated using (owner_id = (select auth.uid()))
    with check (owner_id = (select auth.uid()));
drop policy if exists documents_owner_delete on public.documents;
create policy documents_owner_delete on public.documents
    for delete to authenticated using (owner_id = (select auth.uid()));

drop policy if exists chunks_owner_select on public.document_chunks;
create policy chunks_owner_select on public.document_chunks
    for select to authenticated using (
        exists (
            select 1 from public.documents d
            where d.id = document_id and d.owner_id = (select auth.uid())
        )
    );
drop policy if exists chunks_owner_insert on public.document_chunks;
create policy chunks_owner_insert on public.document_chunks
    for insert to authenticated with check (
        exists (
            select 1 from public.documents d
            where d.id = document_id and d.owner_id = (select auth.uid())
        )
    );
drop policy if exists chunks_owner_delete on public.document_chunks;
create policy chunks_owner_delete on public.document_chunks
    for delete to authenticated using (
        exists (
            select 1 from public.documents d
            where d.id = document_id and d.owner_id = (select auth.uid())
        )
    );

drop policy if exists conversations_owner_select on public.conversations;
create policy conversations_owner_select on public.conversations
    for select to authenticated using (owner_id = (select auth.uid()));
drop policy if exists conversations_owner_insert on public.conversations;
create policy conversations_owner_insert on public.conversations
    for insert to authenticated with check (owner_id = (select auth.uid()));
drop policy if exists conversations_owner_update on public.conversations;
create policy conversations_owner_update on public.conversations
    for update to authenticated using (owner_id = (select auth.uid()))
    with check (owner_id = (select auth.uid()));
drop policy if exists conversations_owner_delete on public.conversations;
create policy conversations_owner_delete on public.conversations
    for delete to authenticated using (owner_id = (select auth.uid()));

drop policy if exists messages_owner_select on public.messages;
create policy messages_owner_select on public.messages
    for select to authenticated using (
        exists (
            select 1 from public.conversations c
            where c.id = conversation_id and c.owner_id = (select auth.uid())
        )
    );
drop policy if exists messages_owner_insert on public.messages;
create policy messages_owner_insert on public.messages
    for insert to authenticated with check (
        exists (
            select 1 from public.conversations c
            where c.id = conversation_id and c.owner_id = (select auth.uid())
        )
    );

drop policy if exists citations_owner_select on public.citations;
create policy citations_owner_select on public.citations
    for select to authenticated using (
        exists (
            select 1
            from public.messages m
            join public.conversations c on c.id = m.conversation_id
            where m.id = message_id and c.owner_id = (select auth.uid())
        )
    );
drop policy if exists citations_owner_insert on public.citations;
create policy citations_owner_insert on public.citations
    for insert to authenticated with check (
        exists (
            select 1
            from public.messages m
            join public.conversations c on c.id = m.conversation_id
            where m.id = message_id and c.owner_id = (select auth.uid())
        )
        and exists (
            select 1 from public.documents d
            where d.id = document_id and d.owner_id = (select auth.uid())
        )
        and exists (
            select 1 from public.document_chunks dc
            where dc.id = chunk_id and dc.document_id = citations.document_id
        )
    );

drop policy if exists feedback_owner_select on public.feedback;
create policy feedback_owner_select on public.feedback
    for select to authenticated using (user_id = (select auth.uid()));
drop policy if exists feedback_owner_insert on public.feedback;
create policy feedback_owner_insert on public.feedback
    for insert to authenticated with check (
        user_id = (select auth.uid())
        and exists (
            select 1
            from public.messages m
            join public.conversations c on c.id = m.conversation_id
            where m.id = message_id and c.owner_id = (select auth.uid())
        )
    );
drop policy if exists feedback_owner_update on public.feedback;
create policy feedback_owner_update on public.feedback
    for update to authenticated using (user_id = (select auth.uid()))
    with check (
        user_id = (select auth.uid())
        and exists (
            select 1
            from public.messages m
            join public.conversations c on c.id = m.conversation_id
            where m.id = message_id and c.owner_id = (select auth.uid())
        )
    );
drop policy if exists feedback_owner_delete on public.feedback;
create policy feedback_owner_delete on public.feedback
    for delete to authenticated using (user_id = (select auth.uid()));

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values (
    'documents',
    'documents',
    false,
    26214400,
    array[
        'application/pdf',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        'text/plain',
        'text/csv',
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'application/vnd.openxmlformats-officedocument.presentationml.presentation'
    ]
)
on conflict (id) do nothing;

drop policy if exists documents_storage_owner_select on storage.objects;
create policy documents_storage_owner_select on storage.objects
    for select to authenticated using (
        bucket_id = 'documents'
        and (storage.foldername(name))[1] = (select auth.uid())::text
    );
drop policy if exists documents_storage_owner_insert on storage.objects;
create policy documents_storage_owner_insert on storage.objects
    for insert to authenticated with check (
        bucket_id = 'documents'
        and (storage.foldername(name))[1] = (select auth.uid())::text
    );
drop policy if exists documents_storage_owner_delete on storage.objects;
create policy documents_storage_owner_delete on storage.objects
    for delete to authenticated using (
        bucket_id = 'documents'
        and (storage.foldername(name))[1] = (select auth.uid())::text
    );
