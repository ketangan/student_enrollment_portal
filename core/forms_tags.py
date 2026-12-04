from django import forms
from django.core import signing
from django.db.models import Q

from core.models import StudentTag


class StudentTagSelectionForm(forms.Form):
    tags = forms.ModelMultipleChoiceField(
        queryset=StudentTag.objects.none(), required=False, widget=forms.CheckboxSelectMultiple,
    )

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, **kwargs)
        if school.features.student_tags_enabled:
            self.fields["tags"].queryset = school.student_tags.filter(is_archived=False)


class BroadcastTagFilterForm(StudentTagSelectionForm):
    pass


class SubmissionTagsForm(forms.Form):
    tags = forms.ModelMultipleChoiceField(
        queryset=StudentTag.objects.none(), required=False,
        widget=forms.CheckboxSelectMultiple,
    )
    new_name = forms.CharField(max_length=64, required=False, label="New tag name")
    version = forms.CharField(widget=forms.HiddenInput)

    def __init__(self, *args, school, submission, selected=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["tags"].queryset = school.student_tags.filter(
            Q(is_archived=False) | Q(pk__in=submission.tags.values_list("pk", flat=True)),
        )
        self.fields["tags"].label_from_instance = lambda tag: tag.name + (" (archived)" if tag.is_archived else "")
        self.submission = submission
        self.initial.update({
            "tags": [tag.pk for tag in selected],
            "version": signing.dumps({"submission": submission.pk, "tags": sorted(tag.pk for tag in selected)}, salt="student-tags"),
        })

    def clean_version(self):
        try:
            version = signing.loads(self.cleaned_data["version"], salt="student-tags")
        except signing.BadSignature:
            raise forms.ValidationError("Reload this page before editing tags.")
        if version.get("submission") != self.submission.pk:
            raise forms.ValidationError("Reload this page before editing tags.")
        return version["tags"]

    def clean_new_name(self):
        name = self.cleaned_data["new_name"]
        if not name:
            return ""
        tag = StudentTag(name=name)
        try:
            tag.clean()
        except forms.ValidationError:
            raise forms.ValidationError("Use a tag name between 1 and 64 characters, without control characters.")
        return tag.name


def tag_management_version(tag):
    return signing.dumps({"id": tag.pk, "school": tag.school_id, "name": tag.name,
                          "is_archived": tag.is_archived}, salt="tag-management")


class TagManagementForm(forms.Form):
    operation = forms.ChoiceField(choices=[(key, key) for key in ("create", "rename", "archive", "restore")])
    name = forms.CharField(max_length=64, required=False)
    version = forms.CharField(required=False)

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("operation") in {"create", "rename"}:
            tag = StudentTag(name=cleaned.get("name", ""))
            try:
                tag.clean()
                cleaned["name"] = tag.name
            except forms.ValidationError as exc:
                self.add_error("name", exc.messages)
        if cleaned.get("operation") != "create":
            try:
                cleaned["expected"] = signing.loads(cleaned.get("version", ""), salt="tag-management")
            except signing.BadSignature:
                self.add_error("version", "Reload this page before changing tags.")
        return cleaned
