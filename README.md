# Deploy and Host Redash on Railway

[![Deploy on Railway](https://railway.com/button.svg)](https://railway.com/deploy/redash-server?referralCode=sLjDXb&utm_medium=integration&utm_source=button&utm_campaign=redash-server)

[Redash](https://github.com/getredash/redash) is an open-source tool for querying your databases with SQL and turning the results into charts, dashboards and alerts that a whole team can use. It connects to PostgreSQL, MySQL, BigQuery, Snowflake, ClickHouse, MongoDB and dozens of other sources. This template runs Redash 26.9.0 from the pinned official image, with an administrator account ready to use.

## About Hosting Redash

- **An administrator from the start.** A new Redash hands the whole installation to the first person who opens its setup page. Here the administrator is created before the site opens, so nobody can claim it first.
- **Four services, wired together.** The Redash web app, a worker for queries and schedules, Postgres for your queries and dashboards, and Redis for the job queue. Everything except the web app stays on the private network.
- **Smaller than upstream's setup.** Redash is loaded once per service and shared by its processes, so it also fits plans with 0.5 GB per service.
- **A clear page instead of a crash loop.** If a variable is wrong or the database can't be reached, the site says what to fix and leaves your data alone.

## Common Use Cases

- Shared dashboards on top of a production replica or a data warehouse
- Letting analysts write and save SQL queries without handing out database passwords
- Alerts to Slack, a webhook or email when a number crosses a threshold

## Dependencies for Redash Hosting

- Postgres 17 and Redis 8, both included

### Deployment Dependencies

- [Redash source on GitHub](https://github.com/getredash/redash)
- [Redash documentation](https://redash.io/help/)
- [Supported data sources](https://redash.io/help/data-sources/supported-data-sources)
- [Template source on GitHub](https://github.com/two-workspaces/redash-server)

### Implementation Details

**Sign in.** Set `ADMIN_EMAIL` to your address when you deploy. When the first deploy has finished, open the Redash service's domain and sign in with that address and `ADMIN_PASSWORD` from the service's **Variables** tab. Those two are only used on the first boot; change the password later in your Redash profile.

**Connect a database.** Go to **Settings > Data Sources > New Data Source**. For a Postgres in the same Railway project, use its private host name (`postgres.railway.internal` or similar) and port 5432. Databases elsewhere need to accept connections from Railway. Use a read-only database user: anyone with full access to a data source can run any SQL that user is allowed to run.

**Add people.** Invite them under **Settings > Users**. Without email set up, Redash shows you the invitation link to pass on yourself.

**Email.** Fill in the `REDASH_MAIL_*` variables on the Redash service; the worker takes them over. Railway allows outbound SMTP on the Pro plan only. Slack, webhook and other alert destinations work on every plan.

**Custom domain.** Add it to the Redash service in Railway, set `REDASH_HOST` to `https://your-domain`, and redeploy both the Redash and the Worker service.

**Memory and cost.** In our tests the web app needed about 350 MB and the worker about 250 MB. With the file cache that Railway counts too, the four services together used 1 to 1.6 GB, roughly $10 to $16 a month at $10 per GB, plus a little CPU and storage; memory limits of 0.5 GB per service keep it near the lower end. Query results pass through the worker's memory, so give the Worker service 1 GB or more if people load hundreds of thousands of rows. With 1 GB it also runs two queries at the same time instead of one.

**Backups.** Your queries, dashboards and data source settings are all in Postgres. Turn on Railway's volume backups for that service, and keep a copy of `REDASH_SECRET_KEY`: without it a restored database can't unlock the data source credentials.

Notes and limits:

- Redash asks redash.io once a day for new versions and sends its own version number. `REDASH_VERSION_CHECK=false` on both services turns that off.
- The JSON and URL data sources refuse private addresses, which protects your other Railway services from people who can write queries.
- This template is independent of the Redash project. Redash is licensed under BSD-2-Clause, and this template's wrapper files under MIT.

## Why Deploy Redash on Railway?

Railway is a singular platform to deploy your infrastructure stack. Railway will host your infrastructure so you don't have to deal with configuration, while allowing you to vertically and horizontally scale it.

By deploying Redash on Railway, you are one step closer to supporting a complete full-stack application with minimal burden. Host your servers, databases, AI agents, and more on Railway.
