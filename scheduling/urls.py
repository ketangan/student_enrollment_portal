from django.urls import path
from core import views_school_dashboard as shared_billing

from . import views
from . import views_calendar
from . import views_session_changes
from . import views_guides
from . import email_settings
from . import views_workshop_followup
from . import views_requests
from . import views_parties
from . import views_staff_parties
from . import views_reservations
from . import views_booking_documents
from . import views_staff_workshops
from . import views_booking_edits
from . import views_preparation
from . import views_checkout
from . import views_customer_edits
from . import square_checkout
from . import views_recovery
from . import views_camps
from . import views_lessons
from . import views_session_editor
from . import teacher_removal
from . import room_dashboard, room_management
from . import views_lesson_changes
from . import views_credits
from . import views_family
from . import views_appointments
from . import school_workspace
from . import views_teacher
from . import views_enrollment_links
from . import views_messages
from . import views_integrations
from . import views_square_connection
from . import views_terminal
from . import views_visits
from . import views_admissions
from . import views_visit_pilot
from .experience_demo import views as experience
from . import views_inventory as inventory

app_name = "scheduling"

urlpatterns = [
    path('<slug:school_slug>/school/rooms/', room_dashboard.index, name='school_rooms'),
    path('<slug:school_slug>/rooms/<int:pk>/delete/', room_management.delete, name='room_delete'),
    path("<slug:school_slug>/payment/<str:token>/calendar/", views_checkout.customer_calendar, name="customer_calendar"),
    path("<slug:school_slug>/reservations/<uuid:public_id>/edit/", views_booking_edits.edit, name="staff_booking_edit"),
    path("<slug:school_slug>/calendar/book/<int:offering_pk>/", views_staff_workshops.create, name="staff_workshop_create"),
    path("<slug:school_slug>/workshops/<int:offering_pk>/schedule/<str:action>/", views_session_changes.schedule, name="workshop_schedule"),
    path("<slug:school_slug>/school/schedule/", school_workspace.school_schedule, name="school_schedule"),
    path("<slug:school_slug>/school/schedule/events/", school_workspace.school_calendar_events, name="school_calendar_events"),
    path("<slug:school_slug>/school/programs/", school_workspace.school_programs, name="school_programs"),
    path("<slug:school_slug>/school/", school_workspace.school_public, name="school_public"),
    path("<slug:school_slug>/classes/", school_workspace.school_classes, name="school_classes"),
    path("<slug:school_slug>/teacher/", views_teacher.schedule, name="teacher_schedule"),
    path("<slug:school_slug>/teacher/availability/", views_teacher.availability, name="teacher_availability"),
    path("<slug:school_slug>/teacher/availability/new/", views_teacher.availability_edit, name="teacher_availability_new"),
    path("<slug:school_slug>/teacher/availability/<int:pk>/", views_teacher.availability_edit, name="teacher_availability_edit"),
    path("<slug:school_slug>/teacher/time-off/", views_teacher.time_off, name="teacher_time_off"),
    path("<slug:school_slug>/lessons/bookings/<uuid:public_id>/enrollment/", views_enrollment_links.link, name="lesson_enrollment_link"),
    path("<slug:school_slug>/lessons/bookings/<uuid:public_id>/enrollment/new/", views_enrollment_links.create_application, name="lesson_enrollment_create"),
    path("<slug:school_slug>/reservations/<uuid:public_id>/documents/<slug:kind>/", views_booking_documents.booking_document, name="booking_document"),
    path("<slug:school_slug>/parties/new/", views_staff_parties.create, name="staff_party_create"),
    path("<slug:school_slug>/workshop-selections/<str:token>/", views_workshop_followup.selections, name="workshop_selections"),
    path("<slug:school_slug>/preparation/", views_preparation.studio_preparation, name="studio_preparation"),
    path("<slug:school_slug>/preparation/<uuid:public_id>/", views_preparation.studio_preparation_update, name="studio_preparation_update"),
    path("square/oauth/callback/", views_square_connection.callback, name="square_oauth_callback"),
    path("<slug:school_slug>/integrations/square/update/", views_square_connection.update, name="square_connection_update"),
    path("<slug:school_slug>/integrations/square/terminals/", views_terminal.settings_update, name="square_terminal_update"),
    path("<slug:school_slug>/reservations/<uuid:public_id>/terminal/", views_terminal.collect, name="terminal_collect"),
    path("<slug:school_slug>/guest-communication/", views_guides.settings, name="guest_communication"),
    path("<slug:school_slug>/settings/email/", email_settings.settings, name="email_settings"),
    path("<slug:school_slug>/settings/email/templates/new/", email_settings.template_edit, name="email_template_new"),
    path("<slug:school_slug>/settings/email/templates/<int:pk>/", email_settings.template_edit, name="email_template_edit"),
    path("<slug:school_slug>/design-guide/", views_guides.download, name="design_guide"),
    path("<slug:school_slug>/design-guide/versions/<int:pk>/", views_guides.download, name="design_guide_version"),
    path("<slug:school_slug>/calendar/events/", views_calendar.events, name="calendar_events"),
    path("<slug:school_slug>/calendar/<str:kind>/<str:pk>/", views_calendar.detail, name="calendar_detail"),
    path("<slug:school_slug>/billing/", shared_billing.school_billing_view, name="school_billing"),
    path("<slug:school_slug>/billing/checkout/", shared_billing.school_billing_checkout_view, name="school_billing_checkout"),
    path("<slug:school_slug>/billing/portal/", shared_billing.school_billing_portal_view, name="school_billing_portal"),
    path("<slug:school_slug>/password/", views.password_change, name="password_change"),
    path("<slug:school_slug>/reservations/<uuid:public_id>/preparation/", views_reservations.preparation_update, name="preparation_update"),
    path("<slug:school_slug>/settings/", inventory.settings_home, name="settings"),
    path("<slug:school_slug>/catalog/", inventory.catalogs, name="catalogs"),
    path("<slug:school_slug>/catalog/<int:catalog_pk>/settings/", inventory.catalog_settings, name="catalog_settings"),
    path("<slug:school_slug>/catalog/<int:catalog_pk>/designs/new/", inventory.design, name="catalog_design_new"),
    path("<slug:school_slug>/catalog/<int:catalog_pk>/designs/<int:pk>/", inventory.design, name="catalog_design_edit"),
    path("<slug:school_slug>/catalog/<int:catalog_pk>/recipes/<int:pk>/", inventory.recipe, name="catalog_recipe"),
    path("<slug:school_slug>/materials/new/", inventory.edit, {"kind": "material"}, name="material_new"),
    path("<slug:school_slug>/materials/<int:pk>/", inventory.edit, {"kind": "material"}, name="material_edit"),
    path("<slug:school_slug>/settings/catalog/new/", inventory.edit, {"kind": "catalog"}, name="inventory_catalog_new"),
    path("<slug:school_slug>/settings/catalog/<int:catalog_pk>/", inventory.catalog_detail, name="inventory_catalog"),
    path("<slug:school_slug>/settings/catalog/<int:catalog_pk>/edit/", inventory.edit, {"kind": "catalog"}, name="inventory_catalog_edit"),
    path("<slug:school_slug>/settings/catalog/<int:catalog_pk>/groups/new/", inventory.edit, {"kind": "group"}, name="inventory_group_new"),
    path("<slug:school_slug>/settings/catalog/<int:catalog_pk>/groups/<int:pk>/", inventory.edit, {"kind": "group"}, name="inventory_group_edit"),
    path("<slug:school_slug>/settings/catalog/<int:catalog_pk>/groups/<int:group_pk>/options/new/", inventory.edit, {"kind": "option"}, name="inventory_option_new"),
    path("<slug:school_slug>/settings/catalog/<int:catalog_pk>/groups/<int:group_pk>/options/<int:pk>/", inventory.edit, {"kind": "option"}, name="inventory_option_edit"),
    path("<slug:school_slug>/settings/catalog/<int:catalog_pk>/items/new/", inventory.edit, {"kind": "item"}, name="inventory_item_new"),
    path("<slug:school_slug>/settings/catalog/<int:catalog_pk>/items/<int:pk>/", inventory.edit, {"kind": "item"}, name="inventory_item_edit"),
    path("<slug:school_slug>/settings/stock/<int:pk>/", inventory.stock_count, name="inventory_stock"),
    path("<slug:school_slug>/reservations/<uuid:public_id>/complete/", views_reservations.reservation_complete, name="reservation_complete"),
    path("<slug:school_slug>/experience/", experience.start, name="experience_start"),
    path("<slug:school_slug>/experience/session/<int:pk>/", experience.choose, name="experience_choose"),
    path("<slug:school_slug>/experience/booking/<uuid:public_id>/", experience.booking, name="experience_booking"),
    path("<slug:school_slug>/experience/booking/<uuid:public_id>/calendar/", experience.calendar, name="experience_calendar"),
    path("<slug:school_slug>/experience/preparation/", experience.preparation, name="experience_preparation"),
    path("<slug:school_slug>/visits/setup/", views_visit_pilot.setup, name="visit_setup"),
    path("<slug:school_slug>/visits/closures/new/", views_visit_pilot.closure, name="visit_closure"),
    path("<slug:school_slug>/visits/closures/<int:pk>/", views_visit_pilot.closure, name="visit_closure_edit"),
    path("<slug:school_slug>/visits/programs/<int:program_pk>/repeat/", views_visit_pilot.repeat, name="visit_repeat"),
    path("<slug:school_slug>/visits/bookings/<uuid:public_id>/change/", views_visit_pilot.staff_change, name="visit_staff_change"),
    path("<slug:school_slug>/visit-access/", views_visit_pilot.recover, name="visit_recover"),
    path("<slug:school_slug>/visit-access/open/", views_visit_pilot.entry, name="visit_entry"),
    path("<slug:school_slug>/tour-booked/<uuid:public_id>/change/", views_visit_pilot.family_change, name="visit_family_change"),
    path("<slug:school_slug>/admissions/settings/", views_admissions.policy, name="admission_policy"),
    path("<slug:school_slug>/admissions/leads/<int:lead_pk>/", views_admissions.case_detail, name="admission_case"),
    path("<slug:school_slug>/tour-booked/<uuid:public_id>/application/", views_admissions.start_application, name="visit_application"),
    path("<slug:school_slug>/playdates/<str:token>/", views_admissions.playdates, name="playdates"),
    path("<slug:school_slug>/playdates/<str:token>/<int:pk>/", views_admissions.book_playdate, name="playdate_book"),
    path("<slug:school_slug>/visits/", views_visits.index, name="visits"),
    path("<slug:school_slug>/visits/new/", views_visits.program_edit, name="visit_program_new"),
    path("<slug:school_slug>/visits/programs/<int:pk>/", views_visits.program_edit, name="visit_program_edit"),
    path("<slug:school_slug>/visits/programs/<int:program_pk>/times/new/", views_visits.slot_edit, name="visit_slot_new"),
    path("<slug:school_slug>/visits/programs/<int:program_pk>/times/<int:pk>/", views_visits.slot_edit, name="visit_slot_edit"),
    path("<slug:school_slug>/visits/bookings/<uuid:public_id>/", views_visits.detail, name="visit_detail"),
    path("<slug:school_slug>/visits/bookings/<uuid:public_id>/update/", views_visits.update, name="visit_update"),
    path("<slug:school_slug>/tours/", views_visits.catalogue, name="visit_catalogue"),
    path("<slug:school_slug>/tours/<int:pk>/", views_visits.book, name="visit_book"),
    path("<slug:school_slug>/tour-booked/<uuid:public_id>/", views_visits.receipt, name="visit_receipt"),
    path("<slug:school_slug>/integrations/", views_integrations.index, name="integrations"),
    path("<slug:school_slug>/features/", views.feature_settings, name="features"),
    path("<slug:school_slug>/messages/", views_messages.inbox, name="messages"),
    path("<slug:school_slug>/messages/<uuid:public_id>/", views_messages.detail, name="message_detail"),
    path("<slug:school_slug>/lessons/notices/<int:pk>/queue/", views_messages.queue_notice, name="lesson_notice_queue"),
    path("<slug:school_slug>/lessons/booking-offers/", views_appointments.setup, name="lesson_booking_setup"),
    path("<slug:school_slug>/lessons/booking-offers/new/", views_appointments.edit_offer, name="lesson_booking_offer_new"),
    path("<slug:school_slug>/lessons/booking-offers/<int:pk>/", views_appointments.edit_offer, name="lesson_booking_offer_edit"),
    path("<slug:school_slug>/trials/", views_appointments.catalogue, name="lesson_trials"),
    path("<slug:school_slug>/trials/continue/", views_appointments.intake_entry, name="trial_intake_entry"),
    path("<slug:school_slug>/trials/payment/<uuid:public_id>/", views_appointments.trial_payment, name="trial_payment"),
    path("<slug:school_slug>/lessons/trials/new/", views_appointments.staff_catalogue, name="staff_lesson_trials"),
    path("<slug:school_slug>/lessons/trials/new/<uuid:public_id>/", views_appointments.staff_select_slot, name="staff_lesson_trial_book"),
    path("<slug:school_slug>/trials/<uuid:public_id>/", views_appointments.select_slot, name="lesson_trial_book"),
    path("<slug:school_slug>/family/book/", views_appointments.catalogue, {"family": True}, name="family_booking"),
    path("<slug:school_slug>/family/book/<uuid:public_id>/", views_appointments.select_slot, {"family": True}, name="family_lesson_book"),
    path("<slug:school_slug>/lesson-booked/<uuid:public_id>/", views_appointments.receipt, name="lesson_booking_receipt"),
    path("<slug:school_slug>/lessons/bookings/", views_appointments.booking_list, name="lesson_bookings"),
    path("<slug:school_slug>/lessons/bookings/<uuid:public_id>/", views_appointments.booking_detail, name="lesson_booking_detail"),
    path("<slug:school_slug>/lessons/family-access/", views_family.access_list, name="family_access"),
    path("<slug:school_slug>/lessons/family-access/<int:pk>/invite/", views_family.invite, name="family_invite"),
    path("<slug:school_slug>/lessons/family-access/<uuid:public_id>/revoke/", views_family.revoke, name="family_revoke"),
    path("<slug:school_slug>/lessons/family-access/<uuid:public_id>/preview/", views_family.preview, name="family_preview"),
    path("<slug:school_slug>/family/access/", views_family.entry, name="family_entry"),
    path("<slug:school_slug>/family/schedule/", views_family.schedule, name="family_schedule"),
    path("<slug:school_slug>/family/sign-out/", views_family.sign_out, name="family_sign_out"),
    path("<slug:school_slug>/lessons/credits/", views_credits.credit_list, name="lesson_credits"),
    path("<slug:school_slug>/lessons/credits/policy/", views_credits.policy, name="lesson_credit_policy"),
    path("<slug:school_slug>/lessons/credits/<uuid:public_id>/", views_credits.detail, name="lesson_credit"),
    path("<slug:school_slug>/lessons/credits/<uuid:public_id>/book/", views_credits.book, name="lesson_credit_book"),
    path("<slug:school_slug>/lessons/credits/<uuid:public_id>/revoke/", views_credits.revoke_credit, name="lesson_credit_revoke"),
    path("<slug:school_slug>/lessons/occurrences/<int:pk>/change/", views_lesson_changes.change, name="lesson_change"),
    path("<slug:school_slug>/lessons/occurrences/<int:pk>/attendance/", views_lesson_changes.attendance, name="lesson_attendance"),
    path("<slug:school_slug>/lessons/settings/", views_lessons.settings, name="lesson_settings"),
    path("<slug:school_slug>/lessons/", views_lessons.home, name="lessons"),
    path("<slug:school_slug>/lessons/setup/", views_lessons.setup, name="lesson_setup"),
    path("<slug:school_slug>/lessons/setup/teachers/<int:pk>/delete/", teacher_removal.review, name="teacher_delete"),
    path("<slug:school_slug>/lessons/setup/<str:kind>/new/", views_lessons.edit_setup, name="lesson_setup_new"),
    path("<slug:school_slug>/lessons/setup/<str:kind>/<int:pk>/edit/", views_lessons.edit_setup, name="lesson_setup_edit"),
    path("<slug:school_slug>/lessons/new/", views_lessons.series_new, name="lesson_series_new"),
    path("<slug:school_slug>/lessons/sessions/<str:session_format>/new/", views_session_editor.editor, name="session_editor_new"),
    path("<slug:school_slug>/lessons/sessions/<str:session_format>/<int:pk>/edit/", views_session_editor.editor, name="session_editor_edit"),
    path("<slug:school_slug>/lessons/series/<uuid:public_id>/", views_lessons.series_detail, name="lesson_series"),
    path("<slug:school_slug>/lessons/occurrences/<int:pk>/cancel/", views_lessons.cancel, name="lesson_cancel"),
    path("<slug:school_slug>/camps/", views_camps.camp_list, name="camps"),
    path("<slug:school_slug>/workshops/<int:offering_pk>/camps/new/", views_camps.camp_edit, name="camp_new"),
    path("<slug:school_slug>/workshops/<int:offering_pk>/camps/<int:pk>/edit/", views_camps.camp_edit, name="camp_edit"),
    path("<slug:school_slug>/camps/<int:pk>/", views_camps.camp_detail, name="camp_detail"),
    path("<slug:school_slug>/camps/<int:pk>/register/", views_camps.camp_register, name="camp_register"),
    path("<slug:school_slug>/camp-received/<uuid:public_id>/", views_camps.camp_received, name="camp_received"),
    path("stripe/test/webhook/", views_checkout.stripe_test_webhook, name="stripe_test_webhook"),
    path("square/test/webhook/", square_checkout.square_test_webhook, name="square_test_webhook"),
    path("square/live/webhook/", square_checkout.square_live_webhook, name="square_live_webhook"),
    path("<slug:school_slug>/square/pay/<str:token>/", square_checkout.square_checkout, name="square_checkout"),
    path("<slug:school_slug>/pay/<str:token>/", views_checkout.customer_payment, name="customer_payment"),
    path("<slug:school_slug>/pay/<str:token>/edit/", views_customer_edits.edit_booking, name="customer_edit_booking"),
    path("", views.index, name="index"),
    path("<slug:school_slug>/", views.workspace, name="workspace"),
    path("<slug:school_slug>/access/", views.access_list, name="access"),
    path("<slug:school_slug>/reservations/", views_reservations.reservation_list, name="reservations"),
    path("<slug:school_slug>/reservations/settings/", views_reservations.reservation_settings, name="reservation_settings"),
    path("<slug:school_slug>/reservations/new/workshop/<uuid:public_id>/", views_reservations.reservation_create, {"kind": "workshop"}, name="reservation_from_workshop"),
    path("<slug:school_slug>/reservations/new/party/<uuid:public_id>/", views_reservations.reservation_create, {"kind": "party"}, name="reservation_from_party"),
    path("<slug:school_slug>/reservations/<uuid:public_id>/", views_reservations.reservation_detail, name="reservation_detail"),
    path("<slug:school_slug>/reservations/<uuid:public_id>/workshop-prep/", views_reservations.reservation_preparation, name="reservation_preparation"),
    path("<slug:school_slug>/reservations/<uuid:public_id>/cancel/", views_reservations.reservation_cancel, name="reservation_cancel"),
    path("<slug:school_slug>/reservations/<uuid:public_id>/confirm/", views_recovery.payment_review, name="payment_review"),
    path("<slug:school_slug>/reservations/<uuid:public_id>/refund/", views_recovery.refund_create, name="refund_create"),
    path("<slug:school_slug>/reservations/<uuid:public_id>/refunds/<uuid:refund_id>/check/", views_recovery.refund_recover, name="refund_recover"),
    path("<slug:school_slug>/locations/", views.locations, name="locations"),
    path("<slug:school_slug>/locations/new/", views.setup_edit, {"kind": "locations"}, name="location_new"),
    path("<slug:school_slug>/locations/<int:pk>/edit/", views.setup_edit, {"kind": "locations"}, name="location_edit"),
    path("<slug:school_slug>/rooms/new/", views.setup_edit, {"kind": "rooms"}, name="room_new"),
    path("<slug:school_slug>/rooms/<int:pk>/edit/", views.setup_edit, {"kind": "rooms"}, name="room_edit"),
    path("<slug:school_slug>/workshops/", views.workshops, name="workshops"),
    path("<slug:school_slug>/workshops/new/", views.setup_edit, {"kind": "workshops"}, name="workshop_new"),
    path("<slug:school_slug>/workshops/<int:pk>/", views.workshop_detail, name="workshop_detail"),
    path("<slug:school_slug>/workshops/<int:pk>/edit/", views.setup_edit, {"kind": "workshops"}, name="workshop_edit"),
    path("<slug:school_slug>/workshops/<int:pk>/publish/", views.publication, {"kind": "workshops"}, name="workshop_publish"),
    path("<slug:school_slug>/workshops/<int:offering_pk>/sessions/new/", views.setup_edit, {"kind": "sessions"}, name="session_new"),
    path("<slug:school_slug>/sessions/<int:pk>/edit/", views.setup_edit, {"kind": "sessions"}, name="session_edit"),
    path("<slug:school_slug>/sessions/<int:pk>/cancel/", views_session_changes.change, {"action": "cancel"}, name="session_cancel"),
    path("<slug:school_slug>/sessions/<int:pk>/publish/", views.publication, {"kind": "sessions"}, name="session_publish"),
    path("<slug:school_slug>/schedule/", views.public_schedule, name="public_schedule"),
    path("<slug:school_slug>/workshops/<int:pk>/party/", views_parties.party_inquiry, name="party_inquiry"),
    path("<slug:school_slug>/party/", views_parties.party_inquiry, name="party_start"),
    path("<slug:school_slug>/guests/<str:token>/", views_parties.guest_list, name="guest_list"),
    path("<slug:school_slug>/reservations/<uuid:public_id>/guests/", views_parties.staff_guest_list, name="staff_guest_list"),
    path("<slug:school_slug>/party-received/<uuid:public_id>/", views_parties.party_received, name="party_received"),
    path("<slug:school_slug>/parties/", views_parties.party_list, name="parties"),
    path("<slug:school_slug>/parties/setup/", views_parties.party_setup, name="party_setup"),
    path("<slug:school_slug>/parties/packages/new/", views.setup_edit, {"kind": "party_packages"}, name="party_package_new"),
    path("<slug:school_slug>/parties/packages/<int:pk>/edit/", views.setup_edit, {"kind": "party_packages"}, name="party_package_edit"),
    path("<slug:school_slug>/parties/<uuid:public_id>/", views_parties.party_detail, name="party_detail"),
    path("<slug:school_slug>/sessions/<int:pk>/request/", views_requests.workshop_request, name="workshop_request"),
    path("<slug:school_slug>/received/<uuid:public_id>/", views_requests.request_received, name="request_received"),
    path("<slug:school_slug>/requests/", views_requests.request_list, name="requests"),
    path("<slug:school_slug>/requests/<uuid:public_id>/", views_requests.request_detail, name="request_detail"),
    path("<slug:school_slug>/requests/<uuid:public_id>/withdraw/", views_requests.request_withdraw, name="request_withdraw"),
    path("<slug:school_slug>/sessions/<int:pk>/preparation/", views_requests.preparation, name="preparation"),
    path("<slug:school_slug>/workshops/<int:offering_pk>/choices/new/", views_requests.choice_edit, name="choice_new"),
    path("<slug:school_slug>/workshops/<int:offering_pk>/choices/<int:group_pk>/edit/", views_requests.choice_edit, name="choice_edit"),
    path("<slug:school_slug>/workshops/<int:offering_pk>/choices/<int:group_pk>/options/new/", views_requests.choice_edit, {"option": True}, name="option_new"),
    path("<slug:school_slug>/workshops/<int:offering_pk>/choices/<int:group_pk>/options/<int:option_pk>/edit/", views_requests.choice_edit, {"option": True}, name="option_edit"),
]
