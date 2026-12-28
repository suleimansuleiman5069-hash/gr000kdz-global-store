-- Persistent support ticket queue and auditable Telegram notification delivery history.
BEGIN;
CREATE TABLE public.support_tickets (
  id uuid PRIMARY KEY,
  telegram_id bigint NOT NULL REFERENCES public.telegram_users(telegram_id) ON DELETE RESTRICT,
  order_id uuid REFERENCES public.orders(id) ON DELETE RESTRICT,
  subject varchar(160) NOT NULL,
  status varchar(24) NOT NULL DEFAULT 'open',
  priority varchar(16) NOT NULL DEFAULT 'normal',
  assigned_admin_id uuid REFERENCES public.admin_users(id) ON DELETE RESTRICT,
  last_message_at timestamptz NOT NULL DEFAULT now(),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT support_ticket_status_ck CHECK (status IN ('open','in_progress','waiting_customer','resolved','closed')),
  CONSTRAINT support_ticket_priority_ck CHECK (priority IN ('low','normal','high','urgent'))
);
CREATE INDEX ix_support_tickets_status_updated ON public.support_tickets(status, updated_at);
CREATE INDEX ix_support_tickets_customer_created ON public.support_tickets(telegram_id, created_at);

CREATE TABLE public.support_ticket_messages (
  id uuid PRIMARY KEY,
  ticket_id uuid NOT NULL REFERENCES public.support_tickets(id) ON DELETE RESTRICT,
  sender_type varchar(16) NOT NULL,
  sender_telegram_id bigint,
  admin_user_id uuid REFERENCES public.admin_users(id) ON DELETE RESTRICT,
  body text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT support_ticket_message_sender_ck CHECK (sender_type IN ('customer','admin','system')),
  CONSTRAINT support_ticket_message_body_ck CHECK (length(body) BETWEEN 1 AND 3500),
  CONSTRAINT support_ticket_message_actor_ck CHECK (
    (sender_type = 'customer' AND sender_telegram_id IS NOT NULL AND admin_user_id IS NULL)
    OR (sender_type = 'admin' AND admin_user_id IS NOT NULL AND sender_telegram_id IS NULL)
    OR (sender_type = 'system' AND sender_telegram_id IS NULL AND admin_user_id IS NULL)
  )
);
CREATE INDEX ix_support_ticket_messages_ticket_created ON public.support_ticket_messages(ticket_id, created_at);

CREATE TABLE public.notification_deliveries (
  id uuid PRIMARY KEY,
  idempotency_key varchar(255) NOT NULL UNIQUE,
  recipient_telegram_id bigint NOT NULL REFERENCES public.telegram_users(telegram_id) ON DELETE RESTRICT,
  channel varchar(16) NOT NULL DEFAULT 'telegram',
  message text NOT NULL,
  status varchar(16) NOT NULL DEFAULT 'pending',
  attempt_count integer NOT NULL DEFAULT 1,
  error_code varchar(128),
  last_attempt_at timestamptz NOT NULL DEFAULT now(),
  sent_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT notification_delivery_channel_ck CHECK (channel = 'telegram'),
  CONSTRAINT notification_delivery_status_ck CHECK (status IN ('pending','sent','failed','unknown')),
  CONSTRAINT notification_delivery_attempt_count_ck CHECK (attempt_count >= 1)
);
CREATE INDEX ix_notification_deliveries_status_created ON public.notification_deliveries(status, created_at);
CREATE INDEX ix_notification_deliveries_recipient_created ON public.notification_deliveries(recipient_telegram_id, created_at);

DO $secure$
DECLARE item record;
BEGIN
  FOR item IN SELECT * FROM (VALUES
    ('support_tickets', 'support_tickets_gr000kdz_app_all', 'SELECT, INSERT, UPDATE'),
    ('support_ticket_messages', 'support_ticket_messages_gr000kdz_app_all', 'SELECT, INSERT'),
    ('notification_deliveries', 'notification_deliveries_gr000kdz_app_all', 'SELECT, INSERT, UPDATE')
  ) AS v(table_name, policy_name, privileges)
  LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', item.table_name);
    EXECUTE format('REVOKE ALL ON TABLE public.%I FROM PUBLIC', item.table_name);
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
      EXECUTE format('REVOKE ALL ON TABLE public.%I FROM anon', item.table_name);
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
      EXECUTE format('REVOKE ALL ON TABLE public.%I FROM authenticated', item.table_name);
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
      EXECUTE format('REVOKE ALL ON TABLE public.%I FROM service_role', item.table_name);
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'gr000kdz_app') THEN
      EXECUTE format('REVOKE ALL ON TABLE public.%I FROM gr000kdz_app', item.table_name);
      EXECUTE format('GRANT %s ON TABLE public.%I TO gr000kdz_app', item.privileges, item.table_name);
      EXECUTE format('CREATE POLICY %I ON public.%I FOR ALL TO gr000kdz_app USING (true) WITH CHECK (true)', item.policy_name, item.table_name);
    END IF;
  END LOOP;
END;
$secure$;
COMMIT;
