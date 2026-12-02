"""Seed corpus of 10 multilingual NileMart E-Commerce & Logistics policy documents."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.rag.ingestion import KnowledgeIngestionService
from app.rag.protocols import EmbeddingProvider
from app.repositories.knowledge_repository import KnowledgeRepository


@dataclass(frozen=True)
class SeedDocumentSpec:
    """Definition of a seeded multilingual policy document."""

    slug: str
    title: str
    category: str
    content: str


NILEMART_KNOWLEDGE_CORPUS: tuple[SeedDocumentSpec, ...] = (
    SeedDocumentSpec(
        slug="shipping-policy",
        title="Standard Shipping Fees & Delivery Timeframes",
        category="shipping",
        content=(
            "NileMart Standard Shipping Policy (سياسة الشحن والتوصيل القياسي): "
            "Cairo and Giza delivery takes 1 to 2 business days and costs 50 EGP. "
            "Alexandria, Delta, and Upper Egypt governorates take 2 to 4 business days "
            "and cost 75 EGP. Free shipping applies automatically to orders above 1,500 EGP.\n\n"
            "الشحن داخل القاهرة والجيزة يستغرق من 1 إلى 2 يوم عمل بمصاريف شحن 50 جنيه، "
            "والشحن للإسكندرية وباقي المحافظات يستغرق من 2 إلى 4 أيام عمل بسعر 75 جنيه. "
            "التوصيل مجاني تماماً لأي أوردر قيمته أعلى من 1500 جنيه."
        ),
    ),
    SeedDocumentSpec(
        slug="express-same-day",
        title="Same-Day Express Delivery in Greater Cairo",
        category="delivery",
        content=(
            "Same-Day Express Delivery (التوصيل السريع في نفس اليوم): "
            "Customers in Cairo and Giza can select Express Delivery for 120 EGP when placing "
            "their order before 2:00 PM. Delivery runs 5:00 PM to 10:00 PM the same day.\n\n"
            "خدمة الشحن السريع في نفس اليوم متاحة داخل القاهرة والجيزة بمصاريف 120 جنيه لو "
            "طلبت الأوردر قبل الساعة 2 الضهر، والمندوب بيوصل من 5 مساءً لحد 10 بالليل."
        ),
    ),
    SeedDocumentSpec(
        slug="return-refund-policy",
        title="14-Day Return, Exchange & Refund Policy",
        category="returns",
        content=(
            "14-Day Return & Refund Policy (سياسة الاسترجاع والاستبدال خلال 14 يوم): "
            "Items can be returned or exchanged free of charge within 14 days of delivery if "
            "unused and in original sealed packaging. Refunds to Visa/Mastercard take 5 to 7 "
            "business days; Cash on Delivery refunds are sent via InstaPay or NileMart Wallet "
            "within 48 hours after quality inspection.\n\n"
            "تقدر ترجع أو تستبدل المنتج مجاناً خلال 14 يوم من الاستلام بشرط حالته الأصلية. "
            "استرداد الفلوس على الفيزا بياخد من 5 لـ 7 أيام عمل، ولو الدفع كاش بتستلم فلوسك "
            "على إنستاباي أو محفظة NileMart خلال 48 ساعة بعد فحص المرتجع."
        ),
    ),
    SeedDocumentSpec(
        slug="payment-methods",
        title="Payment Methods, Cash on Delivery & Installments",
        category="payments",
        content=(
            "Accepted Payment Methods (طرق الدفع والتقسيط): "
            "NileMart accepts Cash on Delivery (COD up to 10,000 EGP), Visa, Mastercard, Meeza, "
            "InstaPay, Vodafone Cash, and 0% interest installments up to 12 months through ValU "
            "and CIB credit cards for orders above 2,000 EGP.\n\n"
            "متاح الدفع كاش عند الاستلام لحد 10 آلاف جنيه، أو ببطاقات فيزا وماستركارد وميزة "
            "وإنستاباي وفودافون كاش. متاح تقسيط بدون فوائد حتى 12 شهر مع فاليو ValU وبطاقات "
            "CIB للطلبات فوق 2000 جنيه."
        ),
    ),
    SeedDocumentSpec(
        slug="electronics-warranty",
        title="1-Year Electronics Warranty & Service Centers",
        category="warranty",
        content=(
            "Electronics Warranty Policy (سياسة ضمان الإلكترونيات لمدة سنة): "
            "All headphones, smart watches, keyboards, and coffee machines carry a 12-month "
            "official agent warranty against manufacturing defects. Physical drops, water damage, "
            "or unauthorized repairs void warranty coverage.\n\n"
            "كل الأجهزة الإلكترونية والسماعات والساعات الذكية عليها ضمان وكيل رسمي لمدة 12 "
            "شهر (سنة كاملة) ضد عيوب الصناعة. الضمان لا يشمل سوء الاستخدام أو الكسر أو السوائل."
        ),
    ),
    SeedDocumentSpec(
        slug="order-cancellation",
        title="Order Cancellation & Shipping Address Modification",
        category="cancellation",
        content=(
            "Cancelling or Modifying an Order (إلغاء الأوردر وتعديل عنوان التوصيل): "
            "Orders in 'processing' status can be cancelled or have their shipping address updated "
            "instantly without fees. Once an order is 'shipped' or 'out_for_delivery', "
            "cancellation is handled by refusing delivery at the doorstep.\n\n"
            "يمكنك إلغاء الطلب أو تعديل عنوان التوصيل مجاناً طالما حالة الأوردر قيد التجهيز "
            "(processing). لو الأوردر اتشحن أو مع المندوب، تقدر ترفض الاستلام بدون أي رسوم."
        ),
    ),
    SeedDocumentSpec(
        slug="damaged-missing-items",
        title="Damaged, Broken, or Missing Item Claims",
        category="damaged_items",
        content=(
            "Damaged or Missing Item Protection (التعويض عن المنتجات التالفة أو الناقصة): "
            "If your parcel arrives damaged, broken, or missing an item, report it within 48 hours "
            "with a clear photo of the shipping label and product. NileMart ships a free priority "
            "replacement or issues an instant full refund.\n\n"
            "لو استلمت منتج مكسور أو تالف أو ناقص من الشحنة، بلغنا خلال 48 ساعة بصورة واضحة "
            "للبوليصة والمنتج، وبنبعتلك بديل فوري مجاناً أو بنرجعلك المبلغ بالكامل فوراً."
        ),
    ),
    SeedDocumentSpec(
        slug="loyalty-promo-codes",
        title="NilePoints Loyalty Rewards & Promo Coupons",
        category="loyalty",
        content=(
            "NilePoints & Discount Coupons (نقاط الولاء وأكواد الخصم): "
            "Earn 10 NilePoints for every 100 EGP spent. Every 100 points equals 10 EGP discount "
            "at checkout. Only one promo coupon code can be applied per order, and coupons cannot "
            "be combined with flash-sale bundles.\n\n"
            "بتكسب 10 نقاط ولاء على كل 100 جنيه بتشتري بيها، وكل 100 نقطة بخصم 10 جنيه. "
            "مسموح باستخدام كود خصم (كوبون) واحد فقط لكل أوردر ولا يدمج مع الفلاش سيل."
        ),
    ),
    SeedDocumentSpec(
        slug="b2b-tax-invoices",
        title="Corporate B2B Orders & Electronic VAT Tax Invoices",
        category="invoices",
        content=(
            "Electronic VAT Invoices & Corporate Orders "
            "(الفاتورة الضريبية الإلكترونية وطلبات الشركات): "
            "NileMart issues Egyptian Tax Authority compliant e-invoices (14% VAT included) for "
            "business orders. Provide your company tax registration number before dispatch to "
            "receive the PDF tax invoice by email.\n\n"
            "نوفر فاتورة ضريبية إلكترونية معتمدة (شاملة ضريبة القيمة المضافة 14%) لطلبات "
            "الشركات والجملة. فقط ابعتلنا رقم التسجيل الضريبي للشركة قبل شحن الطلب."
        ),
    ),
    SeedDocumentSpec(
        slug="branches-support-hours",
        title="Customer Support Working Hours & Pickup Hubs",
        category="support",
        content=(
            "Support Hours & Pickup Hubs (مواعيد العمل وفروع الاستلام): "
            "AI support operates 24/7. Live human specialists are available daily from 9:00 AM "
            "to 11:00 PM Cairo time, including Fridays and Saturdays. Self-pickup hubs are "
            "located in Nasr City (Cairo), Dokki (Giza), and Smouha (Alexandria).\n\n"
            "الدعم الذكي شغال 24 ساعة طول الأسبوع، وفريق خدمة العملاء البشري متاح يومياً من "
            "9 صباحاً حتى 11 مساءً بتوقيت القاهرة بما في ذلك الجمعة والسبت. فروع الاستلام في "
            "مدينة نصر والدقي وسموحة."
        ),
    ),
)


class KnowledgeSeedService:
    """Idempotently indexes the NileMart multilingual knowledge base for a tenant."""

    def __init__(self, session: AsyncSession, embedding_provider: EmbeddingProvider) -> None:
        self._session = session
        self._repo = KnowledgeRepository(session)
        self._ingestion = KnowledgeIngestionService(session, embedding_provider)

    async def seed_corpus(self, tenant_id: UUID) -> int:
        """Index any missing seed documents for the given tenant."""
        indexed_docs = 0
        for spec in NILEMART_KNOWLEDGE_CORPUS:
            existing = await self._repo.get_by_slug(tenant_id, spec.slug)
            if existing is not None:
                continue
            await self._ingestion.upsert_document(
                tenant_id=tenant_id,
                slug=spec.slug,
                title=spec.title,
                category=spec.category,
                content=spec.content,
            )
            indexed_docs += 1
        return indexed_docs
