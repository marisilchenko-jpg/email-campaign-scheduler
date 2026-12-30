# Создание приложения для рассылок и планирования отправки

Реализуй в Claude Code оба задания в одном проекте. Сначала изучи текущие файлы, затем приступай к реализации. Если есть код, сохрани совместимость. Интерфейс и README сделай на русском. Условия второго задания про планирование имеют приоритет над ограничениями первого. Реализуй и перенос времени. Не отправляй внешние письма при проверке, используй локальный SMTP. Укажи, какие проверки требуют аккаунта SendPulse.

## Базовое приложение

Build a lightweight web application for managing contact lists and sending email campaigns through an external SMTP server.

The primary SMTP provider will initially be SendPulse, but the implementation should remain provider-agnostic and work with any standard SMTP server.

The goal is to build a practical MVP without overengineering. Keep the architecture simple, maintainable, reliable, and inexpensive to deploy.
The application should provide:
- SMTP configuration
- Contact list management
- CSV/TXT contact import
- Manual bulk email paste/import
- Email campaign creation
- Basic rich-text email editor
- Sending to one or multiple contact lists
- Persistent background/rate-limited sending
- Campaign and individual email delivery status
- Email open tracking
- Basic campaign statistics
- Unsubscribe and suppression support
- Simple administrator authentication
- Easy deployment
Do not introduce unnecessary microservices, Kafka, Redis, Kubernetes, RabbitMQ, or other infrastructure unless there is a strong technical reason.
Create an application settings page where the administrator can configure:
- SMTP hostname
- SMTP port
- SMTP username
- SMTP password
- Encryption/security mode: STARTTLS, TLS/SSL, or none if supported
- Sender email
- Sender display name
- Optional Reply-To address
SMTP credentials must never be exposed to the browser after being stored.

Store sensitive credentials securely using server-side environment variables or encrypted server-side storage.

Add a Test SMTP connection / Send test email feature.

The application should initially be tested with SendPulse SMTP.
Implement contact list management.

The administrator must be able to:
- Create a list
- Rename a list
- Delete a list
- View contacts
- Add individual contacts
- Edit contacts
- Delete contacts
- Bulk delete contacts
- Search contacts
A contact should initially contain:
- email — required
- firstName — optional
- lastName — optional
Design the data model so additional fields can be introduced later without major refactoring.
Provide a simple bulk input interface where email addresses can be pasted directly into the browser.

Support formats such as:

~~~text
john@example.com anna@example.com test@example.com 
~~~

Also reasonably parse addresses separated by:
- New lines
- Commas
- Semicolons
- Spaces
Validate email addresses before importing them.

Show an import result containing:
- Successfully imported
- Duplicates
- Invalid addresses
- Skipped
Allow uploading:
- .csv
- .txt
TXT files can contain one email per line or use common separators.

For CSV files, build a small import wizard.
Upload CSV.
Detect delimiter and headers when possible.
Show a preview of the first rows.
Allow mapping CSV columns to:
- Email
- First Name
- Last Name
- Ignore
The email column is mandatory.

This is important because CRM systems export CSV files using different column names and structures.

Handle common delimiters:
- Comma
- Semicolon
- Tab
Support UTF-8 properly.

Avoid importing duplicate addresses into the same list.
A contact can potentially belong to multiple lists.

When a campaign targets several lists, the same email address must receive the campaign only once.

Example:

~~~text
List A: a@example.com b@example.com  List B: b@example.com c@example.com 
~~~

A campaign sent to List A + List B should produce only 3 emails, not 4.

Deduplicate recipients before creating sending jobs.

Email comparison should be case-insensitive.
Create a simple email campaign wizard.
- Internal campaign name
- Email subject
- Sender name
- Sender email
- Reply-To if configured
Provide a basic WYSIWYG editor.

Support at least:
- Paragraphs
- Headings
- Bold
- Italic
- Underline
- Links
- Ordered lists
- Unordered lists
- Basic alignment
- Undo/redo
Allow switching to or editing HTML source if reasonably easy to implement.

Do not build a complex email-template designer in the MVP.

Store both the editable content and final HTML.
Support simple variables:

~~~text
{{firstName}} {{lastName}} {{email}} 
~~~

Example:

~~~text
Hello {{firstName}},  We have an update for you. 
~~~

If the variable is unavailable, replace it with an empty string rather than sending the raw placeholder.

Keep the personalization implementation extensible for future custom fields.
During campaign creation, allow selecting one or multiple contact lists.

Show:
- Selected lists
- Total contacts
- Duplicates removed
- Suppressed contacts excluded
- Final unique recipient count
Before sending, display a confirmation screen with:
- Subject
- Sender
- Recipient lists
- Unique recipient count
- Estimated sending duration based on the configured rate limit
Before starting the campaign, provide a Send test email feature.

The administrator enters an email address and receives exactly the email that will be sent by the campaign.

Test emails should not affect campaign statistics.
This is a critical requirement.

SendPulse currently has an approximate limit of 5,000 SMTP emails per hour for the intended account.

Do not simply iterate over 20,000 recipients and send all messages immediately.

Implement a simple persistent sending queue.

Every campaign recipient should have a queue/delivery record.

Delivery statuses:
- QUEUED
- SENDING
- SENT
- FAILED
Keep delivery status and engagement/open status separate.

For example:

~~~text
deliveryStatus = QUEUED | SENDING | SENT | FAILED openedAt = nullable timestamp 
~~~

This avoids mixing SMTP delivery state with engagement state.
Make SMTP rate limits configurable.

Default:

~~~text
SMTP_MAX_EMAILS_PER_HOUR=5000 
~~~

Do not hardcode SendPulse-specific logic throughout the application.

The sending system must ensure the configured hourly limit is not exceeded.

A small safety margin may be used if appropriate.

The implementation must survive application restarts without losing the campaign queue.

Do not rely only on setTimeout() or an in-memory queue.

Pending delivery records must remain persisted in the database.

If the process or serverless function stops, processing must be resumable.
The application should preferably be deployable on Vercel or a similarly inexpensive/free hosting service.

Before implementing the queue, evaluate the limitations of serverless environments.

A continuously running background worker may not be appropriate for Vercel.

Therefore implement the simplest reliable architecture compatible with serverless deployment.

A reasonable approach could be:

~~~text
Database + Scheduled/Cron Endpoint + Short Queue-Processing Batches 
~~~

A worker endpoint can periodically:
1. Claim the next N queued recipients.
2. Send a controlled batch.
3. Update their status.
4. Stop before the serverless execution timeout.
5. Continue during the next invocation.
The database must remain the source of truth.

Protect internal worker/cron endpoints with a secret.

Avoid duplicate sends when two workers execute simultaneously.

Use transactions, row locking, leases, atomic status changes, or another simple mechanism appropriate to the selected database.

Important: Do not blindly force Vercel if its free-tier scheduling or execution restrictions make reliable sending impractical.

First inspect the current deployment constraints and choose the simplest realistic architecture.

Document the trade-offs.

The application should remain portable so it can alternatively run as a normal Docker application on another inexpensive host.
Implement first-party email open tracking.

For every campaign recipient generate a cryptographically random tracking token.

Inject an invisible tracking pixel into the outgoing email:

~~~text
<img   src="https://APP_DOMAIN/api/track/open/TOKEN"   width="1"   height="1"   alt="" /> 
~~~

When the URL is requested:
1. Locate the campaign recipient.
2. Record firstOpenedAt if this is the first request.
3. Increment an open counter if desired.
4. Record lastOpenedAt.
5. Return a valid tiny transparent image.
Do not expose sequential database IDs in tracking URLs.

Use random, unguessable tokens.

The tracking endpoint must be extremely lightweight.

Campaign statistics should distinguish:
- Total opens
- Unique opens
Important: Email open tracking is inherently approximate.

Some clients block remote images, while privacy features and security scanners can fetch tracking images automatically.

Therefore the UI should describe the metric as opens rather than claiming that it proves the human recipient definitely read the email.
Create a campaign list/dashboard.

For every campaign show:
- Campaign name
- Subject
- Created date
- Started date
- Completed date
- Recipient count
- Queued
- Sent
- Failed
- Unique opens
- Open rate
Campaign states:
- DRAFT
- QUEUED
- SENDING
- COMPLETED
- PAUSED
- CANCELLED
Clicking a campaign should open detailed statistics.

Show summary cards:
- Recipients
- Sent
- Pending
- Failed
- Opened
- Unique open rate
Below them show recipient-level records:

~~~text
Email | Delivery Status | Sent At | Opened | First Opened At | Attempts | Last Error 
~~~

Provide:
- Pagination
- Search by email
- Status filter
Do not display SMTP passwords or other secrets anywhere in logs.
SMTP sending may fail temporarily.

Implement a simple retry strategy.

For example:
- Maximum 3 attempts
- Exponential or incremental delay
- After the final unsuccessful attempt mark the recipient as FAILED
Store a short sanitized error message.

Distinguish obvious permanent errors from temporary SMTP/network failures when practical.

Never allow a failed recipient to block the entire campaign.
Implement, if reasonably simple:
- Pause campaign
- Resume campaign
- Cancel campaign
Pause must stop new queue items from being processed while preserving existing state.

Cancel must prevent remaining queued recipients from being sent.

Already sent emails obviously cannot be cancelled.
Add basic unsubscribe functionality.

Every outgoing campaign email should contain an unsubscribe link.

Generate a secure tokenized URL.

When a recipient unsubscribes:
- Store the email in a global suppression/unsubscribe table.
- Prevent future campaigns from sending to that email even if it remains in a contact list.
Show unsubscribed contacts in the admin UI.

Never silently re-subscribe an address because it appears again in an imported CSV.

Where technically possible, add appropriate standard unsubscribe headers such as List-Unsubscribe.
Create a simple global suppression mechanism.

Initially reasons can include:
- UNSUBSCRIBED
- MANUAL
Design it so later we can add:
- HARD_BOUNCE
- COMPLAINT
The sending worker must check suppression before sending.
This is initially a private single-admin tool.

Do not build a complex organization/team/permission system.

Implement simple secure administrator authentication.

All campaign, contact, settings, and SMTP endpoints must require authentication.

Public endpoints should only include what is necessary, such as:
- Open tracking
- Unsubscribe
Use a relational database.

A simple model could include:
- User
- Contact
- ContactList
- ContactListMember
- Campaign
- CampaignList
- CampaignRecipient
- Suppression
- AppSettings
CampaignRecipient should store the snapshot necessary for reliable delivery and statistics.

Do not make historical campaign statistics depend entirely on the current contents of a contact list.

Use proper indexes for:
- Email
- Campaign ID
- Delivery status
- Tracking token
- List membership
Use database migrations.
First inspect the existing repository if one already exists.

If this is a new application, prefer a straightforward TypeScript stack suitable for Vercel.

A reasonable default:
- Next.js
- TypeScript
- React
- PostgreSQL
- Prisma or Drizzle
- Nodemailer for SMTP
- TipTap or another lightweight rich-text editor
- Tailwind/shadcn only if useful
These are suggestions rather than mandatory requirements.

Choose technologies based on simplicity, reliability, and deployment compatibility.
The application must be easy to run locally.

Provide:
- .env.example
- Database migrations
- Seed/admin setup instructions
- README
- Docker Compose for local PostgreSQL if useful
SMTP configuration should be changeable without source-code modifications.

Never commit actual SMTP credentials.
Pay particular attention to:
- SMTP credential protection
- Authentication
- Authorization
- HTML sanitization
- CSV parsing
- File upload limits
- Tracking token entropy
- Unsubscribe token security
- Worker endpoint authentication
- SQL injection
- XSS
- CSRF where relevant
- Preventing duplicate sends
- Preventing arbitrary SMTP relay abuse
Do not allow unauthenticated users to trigger campaigns.

Validate uploaded files and impose reasonable size/contact limits.
Keep the interface clean and practical rather than visually complex.

Main navigation:

~~~text
Dashboard Contacts Lists Campaigns Settings 
~~~

Suggested workflow:

~~~text
Contacts / Lists → Create Campaign → Compose → Select Lists → Preview → Send Test → Confirm → Queue → Campaign Statistics 
~~~

The UI must work well on desktop and remain usable on mobile.
Add these only when they remain simple.
Allow duplicating an old campaign into a new draft.
Show a desktop/mobile-style preview of the composed email.
Generate or allow editing a plain-text alternative to the HTML email.
Allow downloading failed recipient addresses as CSV.
Show simple totals:
- Contacts
- Lists
- Campaigns
- Emails sent recently
- Current queue
- Open rate
Do not implement advanced analytics yet.
Do not implement unless required by the architecture:
- Complex multi-tenancy
- Billing
- Paid plans
- Drag-and-drop Mailchimp-style template builder
- Marketing automation workflows
- A/B testing
- AI email generation
- Complex segmentation
- Redis infrastructure
- Kafka
- RabbitMQ
- Kubernetes
- Elaborate event sourcing
- CRM
- Advanced roles/permissions
- Click tracking
- Bounce webhook processing
- Complaint handling
- Advanced scheduling
Keep extension points reasonable, but do not build future features prematurely.
Never accidentally send the same campaign email twice to the same recipient.

Design the database and worker around this constraint.

Use a unique constraint similar to:

~~~text
UNIQUE(campaignId, normalizedEmail) 
~~~

or another appropriate approach.

Queue processing must be idempotent as far as reasonably possible.

Be particularly careful with:
- Worker crashes
- Serverless timeouts
- Retries
- Concurrent cron invocations
- Campaign pause/resume
- HTTP request retries
Explain any unavoidable edge cases caused by SMTP not providing transactional exactly-once delivery.
Do not immediately write everything into one huge implementation.

Work in phases.
Inspect the repository.

Determine:
- Current stack
- Current deployment model
- Database
- Authentication
- Whether this is a new or existing application
- Vercel/serverless constraints
- SMTP library
- Queue strategy
Create a concise implementation plan.
Implement:
- Database schema
- Migrations
- Indexes
- Constraints
Implement:
- Lists
- Contacts
- Paste import
- CSV/TXT import
- Deduplication
Implement:
- Campaign drafts
- Editor
- Personalization
- List selection
- Preview
- Test email
Implement:
- CampaignRecipient generation
- Persistent queue
- Rate limiting
- Retries
- Concurrency protection
- SMTP sending
- Pause/resume/cancel
Implement:
- Tracking tokens
- Open tracking pixel
- Unique open statistics
- Unsubscribe
- Suppression list
Implement:
- Campaign history
- Statistics
- Recipient-level status
- Filters and search
Prepare:
- Environment configuration
- Production database
- Deployment configuration
- Cron/worker mechanism
- README
Add tests for the most dangerous logic rather than chasing meaningless coverage numbers.

At minimum test:
1. CSV parsing
2. Email normalization
3. Duplicate removal
4. Same recipient appearing in multiple lists
5. Campaign recipient uniqueness
6. Rate-limit calculations
7. Queue claiming/concurrency
8. Retry handling
9. Suppressed recipients never being sent
10. Open tracking
11. Duplicate tracking requests counting as one unique open
12. Campaign pause/resume
13. Personalization
14. Worker restart/resume behavior
Deliver a working MVP, not just an architecture proposal.

At the end:
1. Run linting.
2. Run type checking.
3. Run automated tests.
4. Build the production application.
5. Fix discovered issues.
6. Document local setup.
7. Document production deployment.
8. Provide .env.example.
9. Explain how to configure SendPulse SMTP.
10. Explain how the sending queue and 5,000/hour rate limit work.
11. Explain the limitations of email open tracking.
12. List any limitations imposed by the selected free hosting platform.
When there is a trade-off between sophisticated architecture and a smaller reliable implementation, prefer the smaller reliable implementation.

The intended result: a private, self-hosted mini email campaign manager — something conceptually much smaller than Mailchimp or the complete SendPulse marketing platform, but sufficient for importing contacts, composing campaigns, safely sending them through my SMTP account, monitoring the sending queue, and tracking campaign status and email opens.
[Previous lesson](https://my.prog.academy/lessons/4330)  

## Планирование email-рассылок

В нашем приложении для email-рассылок уже можно создавать кампании, выбирать списки контактов и запускать отправку писем.

Сейчас рассылку можно запустить только сразу. В этом задании необходимо расширить приложение и добавить планирование отправки на определённую дату и время.

### Выбор способа отправки

При создании email-кампании пользователь должен иметь возможность выбрать один из двух вариантов:

- Отправить сейчас — существующее поведение;
- Запланировать отправку — выбрать дату и время, когда должна начаться рассылка.

На последнем этапе создания кампании добавьте выбор способа отправки.

Например:

```text
Когда отправить?  (●) Отправить сейчас ( ) Запланировать  Дата: 15.10.2026 Время: 10:30
```

Поля даты и времени должны отображаться или становиться активными только при выборе варианта «Запланировать».

### Статусы кампании

Для запланированных рассылок добавьте статус:

```text
SCHEDULED
```

Таким образом, кампания может иметь, например, следующие состояния:

- DRAFT — черновик;
- SCHEDULED — запланирована;
- QUEUED — поставлена в очередь;
- SENDING — выполняется отправка;
- COMPLETED — отправка завершена;
- CANCELLED — отменена.

### Хранение даты отправки

Добавьте в модель кампании поле для хранения запланированной даты и времени.

Например:

```text
scheduledAt
```

Конкретный тип поля выберите в соответствии с используемой базой данных и технологиями проекта.

Дата должна храниться таким образом, чтобы сервер мог однозначно определить момент начала рассылки.

### Проверка даты и времени

Пользователь не должен иметь возможности запланировать рассылку на время, которое уже прошло.

Например, если сейчас:

```text
10 октября, 14:00
```

нельзя разрешать создать рассылку на:

```text
10 октября, 12:00
```

Проверьте это не только на frontend, но и на backend.

### Автоматический запуск

Главная часть задания — запланированная рассылка должна запускаться автоматически.

Пользователь не должен возвращаться в приложение и дополнительно нажимать кнопку отправки.

Например:

```text
scheduledAt = 2026-10-15 10:30                  ↓  Наступает 10:30                  ↓  SCHEDULED                  ↓  QUEUED                  ↓  SENDING                  ↓  COMPLETED
```

Используйте существующий механизм очереди отправки проекта. Не создавайте отдельную систему отправки специально для запланированных кампаний.

### Очередь и ограничение скорости

Планирование определяет момент начала рассылки, а не момент доставки всех писем.

Например, пользователь запланировал кампанию из 15 000 писем на 10:00.

Это не означает, что все 15 000 писем должны быть отправлены в 10:00.

В 10:00 кампания должна начать обрабатываться существующей очередью с учётом настроенного ограничения SMTP-сервера.

```text
10:00   ↓ Кампания активируется   ↓ Получатели попадают в очередь   ↓ Rate Limiter   ↓ SMTP
```

Не отключайте и не обходите существующий rate limiting.

### Список кампаний

В общем списке кампаний пользователь должен видеть, что рассылка запланирована.

Например:

```text
Осенняя акция  Status: SCHEDULED Scheduled for: 15.10.2026 10:30 Recipients: 4 850
```

Дата и время должны отображаться в понятном для пользователя формате.

### Отмена отправки

Пока запланированная кампания ещё не начала отправляться, пользователь должен иметь возможность её отменить.

Например:

```text
SCHEDULED → CANCELLED
```

После отмены такая кампания не должна автоматически запускаться при наступлении scheduledAt.

### Часовые пояса

Пользователь указывает время в своём локальном часовом поясе, а сервер приложения может работать в другом часовом поясе.

Например:

```text
Пользователь: Europe/Madrid Сервер: UTC
```

Продумайте, как корректно сохранить время и затем отобразить его пользователю.

Рекомендуется хранить момент отправки в стандартном формате, например UTC, а преобразование выполнять при вводе и отображении даты.

### Перезапуск приложения

Запланированная рассылка не должна потеряться после перезапуска сервера.

Например:

```text
Кампания запланирована на 10:00          ↓  В 09:50 сервер перезапустился          ↓  В 09:55 приложение снова работает          ↓  В 10:00 кампания всё равно должна запуститься
```

Поэтому не следует реализовывать планирование исключительно через setTimeout(), sleep() или другую временную задачу, существующую только в памяти приложения.

Источником информации о запланированных кампаниях должна оставаться база данных.

### Восстановление после сбоя

Подумайте также о следующей ситуации:

```text
Кампания запланирована на 10:00  Сервер не работал с 09:50 до 10:15  В 10:15 приложение снова запустилось
```

После восстановления работы приложение должно обнаружить просроченную кампанию со статусом SCHEDULED и корректно поставить её в очередь.

Необходимо избежать как потери кампании, так и её повторного запуска.

### Проверка работы

После реализации обязательно проверьте:

1. Обычная функция «Отправить сейчас» продолжает работать.
2. Можно выбрать будущую дату и время.
3. Нельзя выбрать время в прошлом.
4. Запланированная кампания получает статус SCHEDULED.
5. Дата отправки сохраняется в базе данных.
6. Кампания автоматически запускается в нужное время.
7. После запуска продолжает работать существующий rate limiting.
8. Запланированную кампанию можно отменить.
9. Отменённая кампания не отправляется.
10. Перезапуск приложения не удаляет запланированные кампании.
11. Просроченная из-за недоступности сервера кампания корректно запускается после восстановления приложения.
12. Одна и та же кампания не запускается дважды.

### Критерии готовности

Задание считается выполненным, если:

- пользователь может выбрать между немедленной и запланированной отправкой;
- можно указать дату и время запуска;
- запланированная кампания сохраняется в базе данных;
- она автоматически запускается в заданное время;
- работает существующая очередь и ограничение скорости SMTP;
- кампанию можно отменить до начала отправки;
- реализация корректно работает после перезапуска приложения;
- существующая функциональность email-рассылок не сломана.

### Дополнительное задание — перенос отправки

Если основная часть выполнена, добавьте возможность изменить дату и время уже запланированной кампании.

Редактирование должно быть доступно только до начала отправки.

Например:

```text
15.10.2026 10:30         ↓ Изменить         ↓ 16.10.2026 09:00
```

После сохранения система должна автоматически использовать новое время запуска.
