from django.db.models import Prefetch

from apps.core.models import ContactChannel

from .models import Organization, OrganizationSection, SectionType


def public_organizations(user, kind=None):
    qs = Organization.objects.visible_to(user)
    if kind:
        qs = qs.filter(kind=kind)
    return qs.defer("description").order_by("order", "name")


def organization_detail_queryset(user, kind):
    return (
        Organization.objects.visible_to(user)
        .filter(kind=kind)
        .prefetch_related(
            Prefetch(
                "sections", queryset=OrganizationSection.objects.filter(is_enabled=True).order_by("order", "id"),
                to_attr="enabled_sections",
            ),
            Prefetch(
                "contacts", queryset=ContactChannel.objects.filter(is_public=True).order_by("order", "id"),
                to_attr="public_contacts",
            ),
        )
    )


def section_items(org, section, user):
    """
    محتوای هر بخش صفحهٔ دبیرخانه. حداکثر ۸ بخش ممکن است ⇒ حداکثر ۸ Query ثابت، مستقل از حجم داده.
    مرتب و محدود به items_limit.
    """
    from apps.educational_content.selectors import public_content_list
    from apps.festivals.selectors import public_festival_list
    from apps.news.selectors import public_news_list
    from apps.reports.selectors import public_report_list
    from apps.teacher_resources.selectors import public_resource_list
    from apps.webinars.selectors import public_webinar_list

    loaders = {
        SectionType.NEWS: (public_news_list, "-published_at"),
        SectionType.WEBINARS: (public_webinar_list, "-starts_at"),
        SectionType.RESOURCES: (public_resource_list, "-published_at"),
        SectionType.CONTENT: (public_content_list, "-published_at"),
        SectionType.CALLS: (public_festival_list, "-published_at"),
        SectionType.REPORTS: (public_report_list, "-published_at"),
    }
    if section.section_type not in loaders:
        return []
    fn, order = loaders[section.section_type]
    return list(fn(user).filter(organizations=org).order_by(order, "-id")[: section.items_limit])
