from django.core.management.base import BaseCommand
from workbench.assessment_guard import expire_due
class Command(BaseCommand):
    help = 'Finalize expired protected assessments using eligible server-saved progress.'
    def handle(self, *args, **options):
        expire_due(limit=500)
        self.stdout.write('Expired assessment finalization checked.')
