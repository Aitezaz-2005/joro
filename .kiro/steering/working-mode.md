# Working Mode

- Simplest solution that works. No new dependency without a reason.
- Paginate lists, avoid N+1, index filter columns, lazy-load routes.
- Tests are required. Run narrow tests during tasks and full suites only at the end. Keep command output short.
- Local test database only (JORO_TEST_DATABASE_URL on 127.0.0.1), never the hosted Supabase project. No test may be skipped.
- Do not stop between tasks unless a test fails after 3 attempts or a decision needs me. Run independent tasks in parallel.
- Keep each spec to at most 25 tasks. Keep review documents short.
- Never put secrets in files, logs or chat.
