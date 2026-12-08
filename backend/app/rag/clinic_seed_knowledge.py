"""Multilingual Knowledge Base corpus for NileSmile Dental Clinic (EN, MSA, ar-EG)."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.rag.ingestion import KnowledgeIngestionService
from app.rag.protocols import EmbeddingProvider
from app.repositories.knowledge_repository import KnowledgeRepository


@dataclass(frozen=True)
class ClinicSeedDoc:
    """Definition of a seeded multilingual dental clinic KB document."""

    slug: str
    title: str
    category: str
    content: str


NILESMILE_CLINIC_CORPUS: tuple[ClinicSeedDoc, ...] = (
    ClinicSeedDoc(
        slug="clinic-hours-locations",
        title="Working Hours, Branches & Parking",
        category="clinic_info",
        content=(
            "NileSmile Dental Clinic Hours & Locations (مواعيد العمل والفروع): "
            "Open Saturday through Thursday from 10:00 AM to 9:00 PM (Africa/Cairo). "
            "Closed Fridays. Main Branch: 18 Road 9, Maadi, Cairo (free patient parking). "
            "Second Branch: Medical Park Premier, 5th Settlement, New Cairo. "
            "Hotline: +20 100 555 0199.\n\n"
            "عيادة NileSmile للأسنان فاتحة من السبت للخميس من 10 صباحاً لحد 9 بالليل، "
            "والجمعة إجازة. فرع المعادي في 18 شارع 9 بجراج مجاني للمرضى، "
            "وفرع التجمع الخامس في ميديكال بارك بريميير."
        ),
    ),
    ClinicSeedDoc(
        slug="services-pricing-guide",
        title="Dental Services Catalog & Transparent EGP Pricing",
        category="pricing",
        content=(
            "NileSmile Transparent Pricing (أسعار خدمات عيادة الأسنان): "
            "Consultation & Digital X-Ray: 400 EGP (30 min). "
            "Ultrasonic Scaling & Polishing: 900 EGP (45 min). "
            "Laser Teeth Whitening (Philips Zoom): 4,500 EGP (60 min). "
            "Composite Tooth-Colored Filling: 1,200 EGP (45 min). "
            "Microscopic Root Canal Treatment: 3,200 EGP (60 min). "
            "E-Max Porcelain Veneer: 6,500 EGP (60 min). "
            "German Dental Implant (Straumann/Bego): 14,500 EGP (90 min). "
            "Clear Aligners / Orthodontics Consultation: 600 EGP (45 min).\n\n"
            "أسعارنا شاملة التعقيم الكامل والأشعة الرقمية: الكشف والأشعة 400 جنيه، "
            "تنظيف الجير والتلميع 900 جنيه، تبييض الليزر زوم 4500 جنيه، الحشو التجميلي "
            "1200 جنيه، حشو العصب بالميكروسكوب 3200 جنيه، الفينير 6500 جنيه، "
            "وزراعة الأسنان الألماني 14500 جنيه."
        ),
    ),
    ClinicSeedDoc(
        slug="value-and-installments",
        title="Why Our Quality Matters, Insurance & 0% Installments",
        category="sales_value",
        content=(
            "Clinical Value & Flexible Payment Options (القيمة الطبية وخيارات التقسيط): "
            "Every treatment includes European Class-B autoclave sterilization, digital "
            "scanning, painless anesthesia, and a written warranty (5 yrs veneers, "
            "10 yrs German implants). Split treatments above 3,000 EGP into 0% interest "
            "installments over 6-12 months via ValU, Souhoola, CIB, or NBE cards. "
            "We accept AXA, Bupa, and MetLife medical insurance reimbursement forms.\n\n"
            "أسعارنا بتشمل خامات ألماني وسويسري أصلية، تعقيم Class-B أوروبي، بنج بدون ألم، "
            "وضمان مكتوب حتى 10 سنين على الزراعة و5 سنين على الفينير. متاح تقسيط بدون فوائد "
            "من 6 لـ 12 شهر مع فاليو ValU وسهولة وبطاقات CIB والأهلي."
        ),
    ),
    ClinicSeedDoc(
        slug="booking-cancellation-policy",
        title="Appointment Booking, Rescheduling & Cancellation Policy",
        category="booking_policy",
        content=(
            "Booking & Cancellation Policy (سياسة الحجز والتعديل والإلغاء): "
            "Appointments can be booked 24/7 via WhatsApp, Telegram, Messenger, or Web Chat. "
            "Free rescheduling or cancellation is allowed up to 6 hours before your visit. "
            "Automated reminders are sent 24 hours before your visit.\n\n"
            "تقدر تحجز أو تعدل أو تلغي موعدك مجاناً قبل الموعد بـ 6 ساعات على الأقل. "
            "بنبعتلك رسالة تذكير تلقائية قبل الزيارة بـ 24 ساعة."
        ),
    ),
    ClinicSeedDoc(
        slug="sterilization-safety-standards",
        title="Sterilization, Infection Control & Safety Protocols",
        category="safety",
        content=(
            "Hospital-Grade Sterilization (بروتوكول التعقيم ومكافحة العدوى): "
            "All instruments undergo ultrasonic enzymatic cleaning, sealed pouching, and "
            "European Class-B vacuum autoclave sterilization with daily spore testing. "
            "Single-use disposables are opened in front of each patient.\n\n"
            "بنطبق أعلى معايير التعقيم الطبي بأجهزة Class-B الأوروبية مع فتح الأدوات "
            "المعقمة والمغلفة أمام المريض مباشرة واستخدام مستلزمات أحادية الاستخدام."
        ),
    ),
    ClinicSeedDoc(
        slug="whitening-preparation-aftercare",
        title="Laser Teeth Whitening Preparation & Aftercare",
        category="treatments",
        content=(
            "Laser Teeth Whitening Guide (دليل تبييض الأسنان بالليزر): "
            "Philips Zoom whitening brightens teeth by 4 to 8 shades in a single 60-minute "
            "session with desensitizing gel included. For 48 hours after whitening, follow "
            "a white diet and avoid coffee, tea, red sauces, and smoking.\n\n"
            "تبييض الأسنان بالليزر بيفتح اللون من 4 لـ 8 درجات في جلسة واحدة 60 دقيقة "
            "مع جل لمنع الحساسية. بعد الجلسة لمدة 48 ساعة ينصح بتجنب القهوة والشاي والتدخين."
        ),
    ),
    ClinicSeedDoc(
        slug="emergency-dental-care",
        title="Urgent Dental Pain & Emergency Protocol",
        category="emergency",
        content=(
            "Emergency Dental Care (حالات الطوارئ وألم الأسنان الشديد): "
            "We reserve same-day emergency slots for severe toothache, swelling, or broken "
            "teeth. Our AI assistant never prescribes antibiotics or painkillers; clinical "
            "emergencies are escalated immediately to our on-duty dentist.\n\n"
            "بنوفر مواعيد طوارئ في نفس اليوم لحالات الألم الشديد أو التورم أو كسر الأسنان. "
            "المساعد الذكي لا يصف أدوية أو تشخيص طبي، وأي حالة طوارئ بتتحول فوراً للدكتور."
        ),
    ),
    ClinicSeedDoc(
        slug="doctors-specialties-guide",
        title="Specialist Dental Team & Credentials",
        category="staff",
        content=(
            "Meet Our Dental Specialists (فريق الأطباء المتخصصين): "
            "Dr. Karim El-Masry — Lead Cosmetic & Implantologist (14 yrs exp). "
            "Dr. Salma Abdelrahman — Senior Orthodontist & Invisalign Specialist. "
            "Dr. Tarek Mansour — Microscopic Endodontist (Painless Root Canal). "
            "Dr. Nourhan Fouad — General & Pediatric Dentist (family care).\n\n"
            "فريقنا يضم د. كريم المصري (تجميل وزراعة أسنان)، د. سلمى عبدالرحمن (تقويم "
            "الأسنان والإنفيزالاين)، د. طارق منصور (حشو عصب بالميكروسكوب بدون ألم)، "
            "ود. نورهان فؤاد (أسنان الأطفال والأسنان العامة)."
        ),
    ),
)


class ClinicKnowledgeSeedService:
    """Idempotently indexes NileSmile Dental Clinic's multilingual KB corpus."""

    def __init__(self, session: AsyncSession, embedding_provider: EmbeddingProvider) -> None:
        self._repo = KnowledgeRepository(session)
        self._ingestion = KnowledgeIngestionService(session, embedding_provider)

    async def seed_corpus(self, tenant_id: UUID) -> int:
        """Index any missing dental clinic documents for a tenant."""
        indexed = 0
        for spec in NILESMILE_CLINIC_CORPUS:
            existing = await self._repo.get_by_slug(tenant_id, spec.slug)
            if existing is not None:
                continue
            await self._ingestion.upsert_document(
                tenant_id=tenant_id,
                slug=spec.slug,
                title=spec.title,
                category=spec.category,
                content=spec.content,
                source_name="nilesmile-clinic-kb",
            )
            indexed += 1
        return indexed
