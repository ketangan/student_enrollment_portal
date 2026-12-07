# Calendar and List data reuse

## Scope and reuse

School Schedule's bounded Day/Week/Month views use the existing calendar surface,
event adapter and authorized event endpoint. List uses the original agenda table,
not the bundled calendar's List view. The existing autoescaped row template is
shared by the fallback table and event responses, with the original columns,
status badges and Details links. No second event store or scheduling service was
introduced. Pagination uses the existing 50-row page size, in memory, retaining
the page in the URL and detail return links.
The school adapter enables `listView`; the booking dashboard (including Plushie)
does not, and retains its Dashboard/Calendar navigation and fetching behavior.
Enrollment-only calendars disabled by existing capabilities retain the server list.

The original server-rendered, paginated list remains available through `static=1`
for no-JavaScript/error fallback. An explicit unbounded `?view=list` retains its
existing upcoming scope; bounded links use the shared component. Both formats
retain the same permissions, filters and permitted session actions. List events
show venue-local start/end times, names, room, status and available roster details.

## Loading and freshness

- Accept a containing initial date window, not only an exact match. This avoids
  re-querying a five-week month when the server has embedded six weeks already.
- Reuse one page-local event window for 30 seconds, keyed to location and fetch
  filters. Program/format filtering is applied to the same raw events in memory.
  There is no localStorage/sessionStorage or cross-school persistent cache.
- Coalesce matching in-flight requests and ignore obsolete responses.
- Calendar/List switching keeps the same loaded events, selected dates and filters.
  A fresh, covered window needs neither a document request nor an event request.
- An expired or uncovered window fetches again on the next view/date/filter
  action. Successful edits and Retry explicitly invalidate data. Instructor/room
  form changes still use the authorized server path and a new page-scoped cache.
  This is not real-time synchronization: other staff's edits may remain unseen
  until the next refresh/action after that short freshness interval.

## Verification and release

Targeted JS cases cover containing windows, switches, modified link clicks,
expiry, in-flight reuse, save invalidation, retry, unsupported windows and List
session actions. Django cases cover bounded deep links, fallback, school/location
isolation, permissions, query counts and the existing booking calendar behavior.

Local Chrome desktop checks: original table columns/status/actions, List/Calendar,
pagination persistence and Details navigation/back. At 390 CSS px, the original
table retains its horizontally scrollable region (687px content / 362px viewport),
with no page-width overflow. Responsive screenshot capture was scaled incorrectly, so physical-phone
visual/touch confirmation remains pending. No production or hosted changes.
Plushie's local preview lacks a scheduling profile; fresh manual Plushie tablet
checks remain pending, not substituted by the passing shared automated tests.

No migration/config activation required. Do not deploy without approval. Rollback
the view reuse, cache and List-only style changes together, restoring server links;
no booking/payment data needs rollback.
