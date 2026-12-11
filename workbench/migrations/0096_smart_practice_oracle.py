from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [('workbench','0095_smart_practice')]
    operations = [
        migrations.AddField(model_name='smartpracticequestion', name='setup_sql', field=models.TextField(blank=True, default='', db_default='')),
        migrations.AlterField(model_name='smartpracticequestion', name='language', field=models.CharField(max_length=8, choices=[('C','C'),('CPP','C++'),('PYTHON','Python'),('SQL','SQL'),('PLSQL','PL/SQL')])),
        migrations.AlterField(model_name='smartpracticequestion', name='comparison', field=models.CharField(max_length=8,default='tokens',choices=[('tokens','Ignore whitespace'),('exact','Exact output / ordered SQL rows'),('rows','SQL rows (ignore order)')])),
    ]
