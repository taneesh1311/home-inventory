import time
import uuid
from datetime import timedelta
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import close_old_connections,transaction
from django.db.models import Q
from django.utils import timezone
from catalog.intake import extract_document
from catalog.models import Document

def process_one():
    now=timezone.now()
    with transaction.atomic():
        doc=Document.objects.filter(Q(state="queued")|Q(state="reading",lease__lt=now)).order_by("pk").first()
        if doc is None:return False
        doc.state="reading";doc.token=uuid.uuid4().hex;doc.lease=now+timedelta(minutes=10);doc.save()
    try:
        result=extract_document(doc.pages,settings.DATA)
        state="ready"
    except Exception:
        result={"warnings":["Extraction failed. The original is available for manual review."]}
        state="manual"
    Document.objects.filter(pk=doc.pk,token=doc.token).update(**result,state=state,lease=None,token="")
    return True

class Command(BaseCommand):
    help="Read uploaded documents locally, recovering expired jobs after restart."
    def add_arguments(self,parser):parser.add_argument("--once",action="store_true")
    def handle(self,*args,**options):
        while True:
            close_old_connections()
            processed=process_one()
            if options["once"]:break
            if not processed:time.sleep(3)
