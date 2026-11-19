from django.db import migrations, models


def copy_legacy_class_to_shared_classes(apps, schema_editor):
    ProjectLabFile = apps.get_model("workbench", "ProjectLabFile")
    alias = schema_editor.connection.alias
    for project_file in ProjectLabFile.objects.using(alias).only("pk", "class_section_id").iterator():
        project_file.shared_classes.add(project_file.class_section_id)


class Migration(migrations.Migration):
    dependencies = [("workbench", "0086_classwork_notifications")]

    operations = [
        migrations.AddField(
            model_name="projectlabfile",
            name="shared_classes",
            field=models.ManyToManyField(blank=True, related_name="shared_project_lab_files", to="workbench.classsection"),
        ),
        migrations.RunPython(copy_legacy_class_to_shared_classes, migrations.RunPython.noop),
    ]
