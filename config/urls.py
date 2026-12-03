from django.urls import path,re_path
from django.views.generic import TemplateView
from catalog import views as v
urlpatterns=[
 path("",v.inventory,name="home"),path("dashboard/",v.today,name="today"),path("login/",v.OwnerLogin.as_view(template_name="catalog/login.html"),name="login"),path("logout/",v.SignOut.as_view(),name="logout"),path("pair/",v.pair_phone,name="pair"),path("pair/key/",v.app_key,name="app_key"),
 path("inventory/",v.inventory,name="inventory"),path("groups/delete/",v.delete_group,name="delete_group"),path("items/new/",v.edit_item,name="new"),path("items/<str:code>/",v.detail,name="item"),path("items/<str:code>/edit/",v.edit_item,name="edit"),path("items/<str:code>/label.png",v.label,name="label"),path("items/<str:code>/label.svg",v.label,{"kind":"svg"},name="label_svg"),path("items/<str:code>/label.pdf",v.label,{"kind":"pdf"},name="label_pdf"),path("items/<str:code>/qr.png",v.label,{"kind":"qr"},name="label_qr"),path("items/<str:code>/calendar/<str:kind>/",v.calendar,name="calendar"),path("items/<str:code>/actions/<str:op>/",v.action,name="action"),
 path("scan/",v.scan,name="scan"),path("documents/",v.documents,name="documents"),path("documents/new/",v.upload,name="upload"),path("documents/<int:pk>/",v.document,name="doc"),path("documents/<int:pk>/files/<str:n>/",v.file,name="file"),
 path("onboarding/",v.onboarding,name="onboarding"),path("api/hub/info",v.hub_info,name="hub_info"),path("api/snapshot",v.snapshot,name="snapshot"),path("settings/devices/",v.devices,name="devices"),path("settings/remote/",v.remote_access,name="remote_access"),
 path("settings/branding/",v.brand_settings,name="branding"),re_path(r"^brand/(?P<name>[a-z0-9-]+\.(?:png|ico))$",v.brand_file,name="brand_file"),path("brand/mark.svg",v.brand_mark,name="brand_mark"),path("manifest.webmanifest",v.manifest,name="manifest"),path("_desktop/enter/",v.desktop_enter,name="desktop_enter"),
 path("people/",v.people,name="people"),path("people/<int:pk>/",v.person,name="person"),path("activity/",v.activity,name="activity"),path("help/",v.help_index,name="help"),path("help/<slug:slug>/",v.help_page,name="help_page"),
 re_path(r"^(?:[iI]/)?(?P<code>[0-9]{8})/?$",v.short,name="short"),
 path("sw.js",TemplateView.as_view(template_name="catalog/sw.js",content_type="application/javascript"))]
