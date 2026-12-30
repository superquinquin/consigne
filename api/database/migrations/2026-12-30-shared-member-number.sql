-- Two members can share the same number in Odoo: main.users.user_code must not be unique.
-- psql_schema.sql only runs on an empty volume, so existing databases need this script.
-- It can run before the new API is deployed, and can be run twice.
--
--   psql --username postgres --set ON_ERROR_STOP=1 --file <this file> <database>

BEGIN;
SET LOCAL lock_timeout = '5s';
ALTER TABLE main.users DROP CONSTRAINT IF EXISTS users_user_code_key;
DROP INDEX IF EXISTS main.idx_users_codes;
COMMIT;
