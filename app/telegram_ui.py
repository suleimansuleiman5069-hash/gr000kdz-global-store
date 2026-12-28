from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

PAGE_SIZE = 6
COUNTRY_PAGE_SIZE = 40
SUPPORTED_LANGUAGES = {"en", "ar", "fr"}

_MESSAGES = {
    "en": {
        "welcome": "Welcome to GR000KdZ Global Marketplace.\nBrowse the published catalog below.",
        "catalog": "Browse the catalog",
        "destination": "Choose destination",
        "destination_prompt": "Choose the destination country for product availability:",
        "worldwide": "Worldwide products",
        "account": "My account",
        "my_orders": "My orders",
        "rewards": "Rewards & VIP",
        "rewards_header": "Your rewards",
        "points_balance": "Points balance: {points}",
        "qualified_referrals": "Qualified referrals: {count}",
        "pending_referrals": "Pending referrals: {count}",
        "vip_level": "VIP level: {level}",
        "vip_expiry": "VIP expires: {expiry}",
        "agent_status": "Agent status: {status}",
        "referral_link": "Your referral link:\n{link}",
        "referral_rules": "Normal referral: 1 point. Approved agent referral: 10 points. Both X and Facebook follow verification plus a successful first purchase are required.",
        "reward_rates": "1 point = $1.50 order discount (keep at least $5 cash due), $1 programming credit, or $0.90 USDT (minimum 30 points).",
        "vip_rules": "VIP thresholds: 200 / 350 / 500 qualified referrals for VIP 1 / 2 / 3. Each VIP activation lasts 60 days.",
        "vip_benefits": "VIP levels and 60-day validity are tracked. Discounts, priority support and exclusive offers are not activated until their rules are approved.",
        "points_expiry": "Points reset at the end of each UTC month. A reminder is sent on the final day.",
        "redeem_credit": "Redeem programming credit",
        "redeem_usdt": "Redeem USDT",
        "apply_agent": "Apply as an agent",
        "agent_submitted": "Your agent application is pending review.",
        "redemption_submitted": "Your redemption request was recorded for review.",
        "redemption_failed": "Redemption could not be completed. Check your points and eligibility.",
        "discount_applied": "Points discount applied. Your updated order total is {amount} {currency}.",
        "pay_now": "Pay now",
        "open_invoice": "Open secure payment page",
        "invoice_error": "Invoice could not be created. Please try again later or contact support.",
        "discount_points": "Apply maximum eligible points discount",
        "back_home": "Back to main menu",
        "orders_empty": "You have no orders yet.",
        "orders_header": "Your latest orders (up to 10):",
        "order_line": "#{order_id} · {status}\n{sku} · {amount} {currency}\n{country} · payment: {payment_status}",
        "view_order": "View #{order_id} · {status}",
        "order_detail_header": "Order #{order_id}",
        "order_sku": "Product",
        "order_destination": "Destination",
        "order_total": "Order total",
        "order_status": "Status",
        "order_payment": "Payment",
        "order_delivery": "Digital delivery",
        "delivery_awaiting_payment": "Awaiting payment",
        "delivery_pending": "Queued",
        "delivery_sending": "Sending",
        "delivery_sent": "Delivered",
        "delivery_failed": "Needs support",
        "delivery_manual_review": "Manual review",
        "order_status_created": "Created",
        "order_status_price_validated": "Price validated",
        "order_status_payment_pending": "Awaiting payment",
        "order_status_payment_confirmed": "Payment confirmed",
        "order_status_digital_delivery_pending": "Digital delivery in progress",
        "order_status_supplier_submitted": "Supplier submitted",
        "order_status_processing": "Processing",
        "order_status_completed": "Completed",
        "order_status_failed": "Failed",
        "order_status_refund_pending": "Refund pending",
        "order_status_refunded": "Refunded",
        "payment_status_unpaid": "Unpaid",
        "payment_status_pending": "Pending",
        "payment_status_confirmed": "Confirmed",
        "payment_status_failed": "Failed",
        "payment_status_refunded": "Refunded",
        "order_timeline": "Status history",
        "order_event_line": "• {status} — {timestamp}",
        "order_back": "Back to my orders",
        "order_not_found": "Order not found or it does not belong to your account.",
        "account_unavailable": "Your account profile is not available yet. Send /start to initialize it.",
        "account_suspended": "Your account is suspended. Contact support for a review.",
        "account_profile": "Your Telegram profile\nTelegram ID: {telegram_id}\nUsername: {username}",
        "username_not_set": "Not set",
        "categories": "Choose a category:",
        "all_products": "All products",
        "empty": "No verified products are available for this destination and category yet.",
        "product_missing": "This product is no longer available for this destination.",
        "product_type": "Category",
        "final_price": "Final price",
        "description": "Description",
        "no_description": "No description provided.",
        "checkout_disabled": "Payments are currently disabled. You can record an unpaid order; verified internal digital delivery remains gated until an approved payment method is enabled. Supplier dispatch is paused.",
        "create_order": "Create unpaid order",
        "choose_country_to_order": "Choose a destination country to order",
        "order_created": "Unpaid order recorded",
        "order_created_detail": "Order: {order_id}\nStatus: {status}\nAmount: {amount} {currency}\nPayment: unpaid. Your digital file is delivered automatically after verified payment.",
        "order_unavailable": "This product is no longer eligible for that destination. Refresh the catalog.",
        "order_conflict": "This order request token conflicts with an earlier request.",
        "back_categories": "Back to categories",
        "back_products": "Back to products",
        "previous": "Previous",
        "next": "Next",
        "status": "Service status",
        "status_text": "Catalog: verified products only.\nPayments: {payments}.\nSupplier fulfillment: paused.",
        "support": "Support",
        "support_text": "Contact official support: @GR000KdZ_SUPPORT",
        "official_channel": "Official channel",
        "digital": "Digital",
        "physical": "Physical",
        "service": "Services",
        "course": "Courses",
        "script": "Scripts",
        "guide": "Guides",
        "telegram_account": "Telegram Accounts",
        "game_card": "Game Cards",
        "connectivity": "Connectivity",
        "mobile_topup": "Mobile Top-ups",
        "internet_topup": "Internet Top-ups",
        "chat_service": "Chat Services",
        "binance_service": "Binance Services",
        "subscription": "Subscriptions",
        "software": "Software",
        "other": "Other",
    },
    "ar": {
        "welcome": "مرحباً بك في GR000KdZ Global Marketplace.\nتصفح المنتجات المنشورة أدناه.",
        "catalog": "تصفح الكتالوج",
        "destination": "اختر بلدك",
        "destination_prompt": "اختر بلد الوجهة لعرض المنتجات المتاحة فيه:",
        "worldwide": "المنتجات المتاحة عالمياً",
        "account": "حسابي",
        "my_orders": "طلباتي",
        "rewards": "النقاط وVIP",
        "rewards_header": "مكافآتك",
        "points_balance": "رصيد النقاط: {points}",
        "qualified_referrals": "الإحالات المؤهلة: {count}",
        "pending_referrals": "الإحالات قيد المراجعة: {count}",
        "vip_level": "مستوى VIP: {level}",
        "vip_expiry": "انتهاء VIP: {expiry}",
        "agent_status": "حالة الوكيل: {status}",
        "referral_link": "رابط الإحالة الخاص بك:\n{link}",
        "referral_rules": "الإحالة العادية: نقطة واحدة. إحالة وكيل معتمد: 10 نقاط. يشترط توثيق متابعة X وFacebook ونجاح أول عملية شراء.",
        "reward_rates": "كل نقطة = خصم 1.50$ على الطلب مع إبقاء 5$ على الأقل للدفع النقدي، أو 1$ رصيد برمجة، أو 0.90 USDT (الحد الأدنى 30 نقطة).",
        "vip_rules": "حدود VIP: 200 / 350 / 500 إحالة مؤهلة للمستويات 1 / 2 / 3. مدة كل تفعيل 60 يوماً.",
        "vip_benefits": "يتم تتبع مستويات VIP ومدة 60 يوماً. الخصومات وأولوية الدعم والعروض الحصرية غير مفعّلة حتى اعتماد قواعدها.",
        "points_expiry": "تُصفّر النقاط في نهاية كل شهر بتوقيت UTC، ويُرسل تذكير في اليوم الأخير.",
        "redeem_credit": "استبدال رصيد برمجة",
        "redeem_usdt": "استبدال USDT",
        "apply_agent": "التقدم لتصبح وكيلاً",
        "agent_submitted": "تم تسجيل طلب الوكالة وهو قيد المراجعة.",
        "redemption_submitted": "تم تسجيل طلب الاستبدال للمراجعة.",
        "redemption_failed": "تعذر تنفيذ الاستبدال. تحقق من رصيدك وشروط الاستحقاق.",
        "discount_applied": "تم تطبيق خصم النقاط. إجمالي الطلب الجديد {amount} {currency}.",
        "pay_now": "ادفع الآن",
        "open_invoice": "فتح صفحة الدفع الآمنة",
        "invoice_error": "تعذر إنشاء الفاتورة حالياً. حاول لاحقاً أو تواصل مع الدعم.",
        "discount_points": "تطبيق أكبر خصم مؤهل بالنقاط",
        "back_home": "العودة للقائمة الرئيسية",
        "orders_empty": "ليس لديك طلبات حتى الآن.",
        "orders_header": "أحدث طلباتك (حتى 10):",
        "order_line": "#{order_id} · {status}\n{sku} · {amount} {currency}\n{country} · الدفع: {payment_status}",
        "view_order": "عرض الطلب #{order_id} · {status}",
        "order_detail_header": "الطلب #{order_id}",
        "order_sku": "المنتج",
        "order_destination": "بلد الوجهة",
        "order_total": "إجمالي الطلب",
        "order_status": "الحالة",
        "order_payment": "الدفع",
        "order_delivery": "التسليم الرقمي",
        "delivery_awaiting_payment": "بانتظار الدفع",
        "delivery_pending": "في قائمة التسليم",
        "delivery_sending": "جارٍ الإرسال",
        "delivery_sent": "تم التسليم",
        "delivery_failed": "يتطلب الدعم",
        "delivery_manual_review": "مراجعة يدوية",
        "order_status_created": "تم الإنشاء",
        "order_status_price_validated": "تم التحقق من السعر",
        "order_status_payment_pending": "بانتظار الدفع",
        "order_status_payment_confirmed": "تم تأكيد الدفع",
        "order_status_digital_delivery_pending": "التسليم الرقمي جارٍ",
        "order_status_supplier_submitted": "أُرسل للمورد",
        "order_status_processing": "قيد المعالجة",
        "order_status_completed": "مكتمل",
        "order_status_failed": "فشل",
        "order_status_refund_pending": "الاسترداد قيد الانتظار",
        "order_status_refunded": "تم الاسترداد",
        "payment_status_unpaid": "غير مدفوع",
        "payment_status_pending": "قيد الانتظار",
        "payment_status_confirmed": "مؤكد",
        "payment_status_failed": "فشل",
        "payment_status_refunded": "مسترد",
        "order_timeline": "سجل الحالات",
        "order_event_line": "• {status} — {timestamp}",
        "order_back": "العودة إلى طلباتي",
        "order_not_found": "الطلب غير موجود أو لا يتبع حسابك.",
        "account_unavailable": "ملف حسابك غير متاح حالياً. أرسل /start لتهيئته.",
        "account_suspended": "حسابك موقوف مؤقتاً. تواصل مع الدعم لطلب المراجعة.",
        "account_profile": "ملفك على Telegram\nمعرّف Telegram: {telegram_id}\nاسم المستخدم: {username}",
        "username_not_set": "غير محدد",
        "categories": "اختر القسم:",
        "all_products": "جميع المنتجات",
        "empty": "لا توجد منتجات موثقة التوفر لهذا البلد والقسم حالياً.",
        "product_missing": "هذا المنتج لم يعد متاحاً لبلد الوجهة.",
        "product_type": "القسم",
        "final_price": "السعر النهائي",
        "description": "الوصف",
        "no_description": "لا يوجد وصف متاح.",
        "checkout_disabled": "الدفع معطّل حالياً. يمكنك تسجيل طلب غير مدفوع؛ ويظل تسليم المنتجات الرقمية الداخلية مشروطاً بتأكيد دفع معتمد. إرسال الطلبات إلى الموردين متوقف.",
        "create_order": "إنشاء طلب غير مدفوع",
        "choose_country_to_order": "اختر بلد الوجهة لإنشاء الطلب",
        "order_created": "تم تسجيل طلب غير مدفوع",
        "order_created_detail": "الطلب: {order_id}\nالحالة: {status}\nالمبلغ: {amount} {currency}\nالدفع: غير مدفوع. سيتم إرسال الملف الرقمي تلقائياً بعد تأكيد الدفع.",
        "order_unavailable": "لم يعد المنتج مؤهلاً لهذا البلد. حدّث الكتالوج.",
        "order_conflict": "رمز الطلب مستخدم مسبقاً مع بيانات مختلفة.",
        "back_categories": "العودة إلى الأقسام",
        "back_products": "العودة إلى المنتجات",
        "previous": "السابق",
        "next": "التالي",
        "status": "حالة الخدمة",
        "status_text": "الكتالوج: المنتجات الموثقة فقط.\nالدفع: {payments}.\nتنفيذ الموردين: متوقف حالياً.",
        "support": "الدعم",
        "support_text": "لفتح تذكرة أرسل /support ثم رسالتك. للرد استخدم /support-reply TICKET_UUID MESSAGE.",
        "official_channel": "القناة الرسمية",
        "digital": "رقمي",
        "physical": "منتجات مادية",
        "service": "خدمات",
        "course": "دورات",
        "script": "برمجيات",
        "guide": "أدلة",
        "telegram_account": "حسابات Telegram",
        "game_card": "بطاقات الألعاب",
        "connectivity": "خدمات الاتصال",
        "mobile_topup": "تعبئة الهاتف",
        "internet_topup": "تعبئة الإنترنت",
        "chat_service": "خدمات المحادثة",
        "binance_service": "خدمات Binance",
        "subscription": "اشتراكات",
        "software": "برمجيات",
        "other": "أخرى",
    },
    "fr": {
        "welcome": "Bienvenue sur GR000KdZ Global Marketplace.\nConsultez le catalogue publié ci-dessous.",
        "catalog": "Parcourir le catalogue",
        "destination": "Choisir le pays",
        "destination_prompt": "Choisissez le pays de destination pour afficher les produits disponibles :",
        "worldwide": "Produits disponibles dans le monde entier",
        "account": "Mon compte",
        "my_orders": "Mes commandes",
        "rewards": "Récompenses et VIP",
        "rewards_header": "Vos récompenses",
        "points_balance": "Solde de points : {points}",
        "qualified_referrals": "Parrainages qualifiés : {count}",
        "pending_referrals": "Parrainages en attente : {count}",
        "vip_level": "Niveau VIP : {level}",
        "vip_expiry": "Expiration VIP : {expiry}",
        "agent_status": "Statut agent : {status}",
        "referral_link": "Votre lien de parrainage :\n{link}",
        "referral_rules": "Parrainage normal : 1 point. Agent approuvé : 10 points. La vérification des abonnements X et Facebook et un premier achat réussi sont requis.",
        "reward_rates": "1 point = 1,50 $ de réduction (au moins 5 $ restent à payer), 1 $ de crédit programmation ou 0,90 USDT (minimum 30 points).",
        "vip_rules": "Seuils VIP : 200 / 350 / 500 parrainages qualifiés pour les niveaux 1 / 2 / 3. Chaque activation dure 60 jours.",
        "vip_benefits": "Les niveaux VIP et leur validité de 60 jours sont suivis. Les remises, l'assistance prioritaire et les offres exclusives ne sont pas activées avant validation de leurs règles.",
        "points_expiry": "Les points sont réinitialisés à la fin de chaque mois UTC. Un rappel est envoyé le dernier jour.",
        "redeem_credit": "Échanger contre du crédit programmation",
        "redeem_usdt": "Échanger contre USDT",
        "apply_agent": "Devenir agent",
        "agent_submitted": "Votre demande d'agent est en attente de validation.",
        "redemption_submitted": "Votre demande d'échange a été enregistrée pour examen.",
        "redemption_failed": "Échange impossible. Vérifiez vos points et les conditions.",
        "discount_applied": "Réduction appliquée. Nouveau total : {amount} {currency}.",
        "pay_now": "Payer maintenant",
        "open_invoice": "Ouvrir la page de paiement sécurisée",
        "invoice_error": "Impossible de créer la facture. Réessayez plus tard ou contactez le support.",
        "discount_points": "Appliquer la réduction maximale en points",
        "back_home": "Retour au menu principal",
        "orders_empty": "Vous n'avez pas encore de commande.",
        "orders_header": "Vos dernières commandes (10 maximum) :",
        "order_line": "#{order_id} · {status}\n{sku} · {amount} {currency}\n{country} · paiement : {payment_status}",
        "view_order": "Voir la commande #{order_id} · {status}",
        "order_detail_header": "Commande #{order_id}",
        "order_sku": "Produit",
        "order_destination": "Destination",
        "order_total": "Total de la commande",
        "order_status": "Statut",
        "order_payment": "Paiement",
        "order_delivery": "Livraison numérique",
        "delivery_awaiting_payment": "En attente du paiement",
        "delivery_pending": "En file d'attente",
        "delivery_sending": "Envoi en cours",
        "delivery_sent": "Livré",
        "delivery_failed": "Assistance requise",
        "delivery_manual_review": "Vérification manuelle",
        "order_status_created": "Créée",
        "order_status_price_validated": "Prix vérifié",
        "order_status_payment_pending": "En attente de paiement",
        "order_status_payment_confirmed": "Paiement confirmé",
        "order_status_digital_delivery_pending": "Livraison numérique en cours",
        "order_status_supplier_submitted": "Transmise au fournisseur",
        "order_status_processing": "En traitement",
        "order_status_completed": "Terminée",
        "order_status_failed": "Échec",
        "order_status_refund_pending": "Remboursement en attente",
        "order_status_refunded": "Remboursée",
        "payment_status_unpaid": "Non payé",
        "payment_status_pending": "En attente",
        "payment_status_confirmed": "Confirmé",
        "payment_status_failed": "Échec",
        "payment_status_refunded": "Remboursé",
        "order_timeline": "Historique des statuts",
        "order_event_line": "• {status} — {timestamp}",
        "order_back": "Retour à mes commandes",
        "order_not_found": "Commande introuvable ou non associée à votre compte.",
        "account_unavailable": "Votre profil n’est pas encore disponible. Envoyez /start pour l’initialiser.",
        "account_suspended": "Votre compte est suspendu. Contactez le support pour demander un réexamen.",
        "account_profile": "Votre profil Telegram\nID Telegram : {telegram_id}\nNom d’utilisateur : {username}",
        "username_not_set": "Non défini",
        "categories": "Choisissez une catégorie :",
        "all_products": "Tous les produits",
        "empty": "Aucun produit dont la disponibilité est vérifiée pour ce pays et cette catégorie.",
        "product_missing": "Ce produit n'est plus disponible pour cette destination.",
        "product_type": "Catégorie",
        "final_price": "Prix final",
        "description": "Description",
        "no_description": "Aucune description disponible.",
        "checkout_disabled": "Les paiements sont actuellement désactivés. Vous pouvez enregistrer une commande non payée ; la livraison numérique interne reste conditionnée à un paiement vérifié. L’envoi aux fournisseurs est suspendu.",
        "create_order": "Créer une commande non payée",
        "choose_country_to_order": "Choisissez un pays de destination pour commander",
        "order_created": "Commande non payée enregistrée",
        "order_created_detail": "Commande : {order_id}\nStatut : {status}\nMontant : {amount} {currency}\nPaiement : non payé. Soumission fournisseur et livraison désactivées.",
        "order_unavailable": "Ce produit n’est plus éligible pour cette destination. Actualisez le catalogue.",
        "order_conflict": "Ce jeton de commande est déjà associé à une autre demande.",
        "back_categories": "Retour aux catégories",
        "back_products": "Retour aux produits",
        "previous": "Précédent",
        "next": "Suivant",
        "status": "État du service",
        "status_text": "Catalogue : produits vérifiés uniquement.\nPaiements : {payments}.\nExécution fournisseur : suspendue.",
        "support": "Assistance",
        "support_text": "Ouvrez un ticket avec /support MESSAGE. Répondez avec /support-reply TICKET_UUID MESSAGE.",
        "official_channel": "Canal officiel",
        "digital": "Numérique",
        "physical": "Physique",
        "service": "Services",
        "course": "Formations",
        "script": "Scripts",
        "guide": "Guides",
        "telegram_account": "Comptes Telegram",
        "game_card": "Cartes de jeu",
        "connectivity": "Connectivité",
        "mobile_topup": "Recharges mobiles",
        "internet_topup": "Recharges Internet",
        "chat_service": "Services de chat",
        "binance_service": "Services Binance",
        "subscription": "Abonnements",
        "software": "Logiciels",
        "other": "Autre",
    },
}


def language_for(language_code: str | None) -> str:
    if not language_code:
        return "en"
    language = language_code.lower().replace("_", "-").split("-", maxsplit=1)[0]
    return language if language in SUPPORTED_LANGUAGES else "en"


def tr(language: str, key: str) -> str:
    selected = language if language in SUPPORTED_LANGUAGES else "en"
    return _MESSAGES[selected].get(key, _MESSAGES["en"].get(key, key))


def clamp_page(page: int, total: int, page_size: int = PAGE_SIZE) -> int:
    if page_size < 1:
        raise ValueError("page_size must be positive")
    last_page = max(0, (max(total, 0) - 1) // page_size)
    return min(max(page, 0), last_page)


_PRODUCT_TYPE_TOKENS = {
    "digital": "d",
    "physical": "p",
    "service": "sv",
    "course": "c",
    "script": "sc",
    "guide": "g",
    "telegram_account": "ta",
    "game_card": "gc",
    "connectivity": "cn",
    "mobile_topup": "mt",
    "internet_topup": "it",
    "chat_service": "cs",
    "binance_service": "bs",
    "subscription": "su",
    "software": "sw",
    "other": "o",
}
_TOKEN_PRODUCT_TYPES = {token: product_type for product_type, token in _PRODUCT_TYPE_TOKENS.items()}


def category_token(category: str) -> str:
    if category == "all":
        return "a"
    return _PRODUCT_TYPE_TOKENS[category]


def category_from_token(token: str) -> str | None:
    if token == "a":
        return "all"
    return _TOKEN_PRODUCT_TYPES.get(token)


def _country_token(destination_country: str | None) -> str:
    return destination_country.upper() if destination_country else "WW"


def country_keyboard(
    countries: Sequence[str], language: str, page: int = 0
) -> InlineKeyboardMarkup:
    total_pages = max(1, (len(countries) + COUNTRY_PAGE_SIZE - 1) // COUNTRY_PAGE_SIZE)
    selected_page = clamp_page(page, len(countries), COUNTRY_PAGE_SIZE)
    start = selected_page * COUNTRY_PAGE_SIZE
    selected = countries[start:start + COUNTRY_PAGE_SIZE]
    rows = [[InlineKeyboardButton(
        text=tr(language, "worldwide"), callback_data="country:WW"
    )]]
    for index in range(0, len(selected), 2):
        pair = selected[index:index + 2]
        rows.append([
            InlineKeyboardButton(text=code, callback_data=f"country:{code}")
            for code in pair
        ])
    navigation = []
    if selected_page > 0:
        navigation.append(InlineKeyboardButton(
            text=tr(language, "previous"), callback_data=f"countries:{selected_page - 1}"
        ))
    if selected_page + 1 < total_pages:
        navigation.append(InlineKeyboardButton(
            text=tr(language, "next"), callback_data=f"countries:{selected_page + 1}"
        ))
    if navigation:
        rows.append(navigation)
    rows.append([InlineKeyboardButton(
        text=tr(language, "official_channel"), url="https://t.me/GR000KdZ_GLOBAL_STORE"
    )])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def category_keyboard(
    categories: Sequence[str], language: str, destination_country: str | None = None
) -> InlineKeyboardMarkup:
    country = _country_token(destination_country)
    rows = [
        [InlineKeyboardButton(
            text=tr(language, category) if category in _MESSAGES["en"] else category.title(),
            callback_data=f"category:{category_token(category)}:0:{country}",
        )]
        for category in categories
    ]
    rows.insert(0, [InlineKeyboardButton(
        text=tr(language, "all_products"), callback_data=f"category:a:0:{country}"
    )])
    rows.append([InlineKeyboardButton(
        text=tr(language, "destination"), callback_data="menu:destination"
    )])
    rows.append([InlineKeyboardButton(
        text=tr(language, "official_channel"), url="https://t.me/GR000KdZ_GLOBAL_STORE"
    )])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def main_menu_keyboard(language: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=tr(language, "catalog"), callback_data="catalog:home")],
        [InlineKeyboardButton(text=tr(language, "destination"), callback_data="menu:destination")],
        [InlineKeyboardButton(text=tr(language, "account"), callback_data="menu:account")],
        [InlineKeyboardButton(text=tr(language, "my_orders"), callback_data="menu:orders")],
        [InlineKeyboardButton(text=tr(language, "rewards"), callback_data="menu:rewards")],
        [
            InlineKeyboardButton(text=tr(language, "status"), callback_data="menu:status"),
            InlineKeyboardButton(text=tr(language, "support"), callback_data="menu:support"),
        ],
        [InlineKeyboardButton(
            text=tr(language, "official_channel"), url="https://t.me/GR000KdZ_GLOBAL_STORE"
        )],
    ])


def category_page_title(category: str, page: int, language: str) -> str:
    label = tr(language, "all_products") if category == "all" else tr(language, category)
    if label == category:
        label = category.replace("_", " ").title()
    return f"{label} — {page + 1}"


def format_minor_units(amount_minor: int) -> str:
    return f"{amount_minor // 100}.{amount_minor % 100:02d}"


def product_list_keyboard(
    products: Sequence[Any],
    language: str,
    category: str,
    page: int,
    total: int,
    destination_country: str | None = None,
) -> InlineKeyboardMarkup:
    country = _country_token(destination_country)
    rows = []
    for product in products:
        label = f"{product.title[:38]} — {format_minor_units(product.base_price_minor)} {product.currency}"
        rows.append([InlineKeyboardButton(
            text=label[:60],
            callback_data=f"product:{product.id}:{category_token(category)}:{page}:{country}",
        )])

    navigation = []
    if page > 0:
        navigation.append(InlineKeyboardButton(
            text=tr(language, "previous"),
            callback_data=f"category:{category_token(category)}:{page - 1}:{country}",
        ))
    if (page + 1) * PAGE_SIZE < total:
        navigation.append(InlineKeyboardButton(
            text=tr(language, "next"),
            callback_data=f"category:{category_token(category)}:{page + 1}:{country}",
        ))
    if navigation:
        rows.append(navigation)
    rows.append([InlineKeyboardButton(
        text=tr(language, "back_categories"), callback_data=f"catalog:home:{country}"
    )])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def product_detail_keyboard(
    language: str,
    category: str,
    page: int,
    destination_country: str | None = None,
    *,
    product_id: str | None = None,
    request_token: str | None = None,
) -> InlineKeyboardMarkup:
    country = _country_token(destination_country)
    rows = []
    if destination_country is not None and product_id and request_token:
        callback_data = f"order:{product_id}:{country}:{request_token}"
        if len(callback_data.encode("utf-8")) > 64:
            raise ValueError("Telegram order callback data exceeds 64 bytes")
        rows.append([InlineKeyboardButton(
            text=tr(language, "create_order"), callback_data=callback_data
        )])
    elif destination_country is None:
        rows.append([InlineKeyboardButton(
            text=tr(language, "choose_country_to_order"),
            callback_data="menu:destination",
        )])
    rows.extend([
        [InlineKeyboardButton(
            text=tr(language, "back_products"),
            callback_data=f"category:{category_token(category)}:{page}:{country}",
        )],
        [InlineKeyboardButton(
            text=tr(language, "back_categories"), callback_data=f"catalog:home:{country}"
        )],
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def product_detail_text(product: Any, language: str) -> str:
    description = (product.description or "").strip() or tr(language, "no_description")
    description = description[:900]
    metadata = getattr(product, "product_metadata", {}) or {}
    if not isinstance(metadata, dict):
        metadata = {}
    product_type = metadata.get("display_type", product.product_type)
    category = tr(language, product_type) if product_type in _MESSAGES["en"] else product_type
    price = f"{format_minor_units(product.base_price_minor)} {product.currency}"
    return (
        f"{product.title}\n\n"
        f"{tr(language, 'product_type')}: {category}\n"
        f"{tr(language, 'final_price')}: {price}\n\n"
        f"{tr(language, 'description')}:\n{description}\n\n"
        f"{tr(language, 'checkout_disabled')}"
    )


def account_profile_text(telegram_id: int, username: str | None, language: str) -> str:
    display_username = f"@{username}" if username else tr(language, "username_not_set")
    return tr(language, "account_profile").format(
        telegram_id=telegram_id,
        username=display_username,
    )


def order_history_text(orders: Sequence[Any], language: str) -> str:
    if not orders:
        return tr(language, "orders_empty")
    lines = [tr(language, "orders_header")]
    for order in orders[:10]:
        lines.append(tr(language, "order_line").format(
            order_id=str(order.id)[:8],
            status=order.status,
            sku=order.product_sku,
            amount=format_minor_units(order.amount_minor),
            currency=order.currency,
            country=order.destination_country,
            payment_status=order.payment_status,
        ))
    return "\n\n".join(lines)



def rewards_text(summary: dict[str, Any], language: str) -> str:
    level = f"VIP {summary['vip_level']}" if summary["vip_level"] else "None"
    expiry = summary["vip_expires_at"] or "—"
    return "\n".join([
        tr(language, "rewards_header"),
        tr(language, "points_balance").format(points=summary["points"]),
        tr(language, "qualified_referrals").format(count=summary["qualified_referrals"]),
        tr(language, "pending_referrals").format(count=summary["pending_referrals"]),
        tr(language, "vip_level").format(level=level),
        tr(language, "vip_expiry").format(expiry=expiry),
        tr(language, "agent_status").format(status=summary["agent_status"]),
        "",
        tr(language, "referral_link").format(link=summary["referral_link"]),
        "",
        tr(language, "referral_rules"),
        "",
        tr(language, "reward_rates"),
        tr(language, "vip_rules"),
        tr(language, "vip_benefits"),
        tr(language, "points_expiry"),
    ])


def rewards_keyboard(language: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=tr(language, "redeem_credit"), callback_data="reward:credit")],
        [InlineKeyboardButton(text=tr(language, "redeem_usdt"), callback_data="reward:usdt")],
        [InlineKeyboardButton(text=tr(language, "apply_agent"), callback_data="agent:apply")],
        [InlineKeyboardButton(text=tr(language, "back_home"), callback_data="menu:home")],
    ])


def pay_order_keyboard(order_id: str, language: str) -> InlineKeyboardMarkup:
    callback_data = f"payorder:{order_id}"
    if len(callback_data.encode("utf-8")) > 64:
        raise ValueError("Telegram payment callback exceeds 64 bytes")
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=tr(language, "pay_now"), callback_data=callback_data)
    ]])


def invoice_link_keyboard(invoice_url: str, language: str) -> InlineKeyboardMarkup:
    if not invoice_url.startswith("https://"):
        raise ValueError("Payment invoice URL must use HTTPS")
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=tr(language, "open_invoice"), url=invoice_url)
    ]])



def order_history_keyboard(orders: Sequence[Any], language: str) -> InlineKeyboardMarkup:
    rows = []
    for order in orders[:10]:
        order_id = str(order.id)
        callback_data = f"orderview:{order_id}"
        if len(callback_data.encode("utf-8")) > 64:
            raise ValueError("Telegram order detail callback exceeds 64 bytes")
        rows.append([InlineKeyboardButton(
            text=tr(language, "view_order").format(order_id=order_id[:8], status=order.status),
            callback_data=callback_data,
        )])
    rows.append([InlineKeyboardButton(
        text=tr(language, "order_back"), callback_data="menu:home"
    )])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def order_created_keyboard(
    order_id: str,
    status: str,
    language: str,
    *,
    payment_available: bool = False,
) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(
        text=tr(language, "view_order").format(order_id=order_id[:8], status=status),
        callback_data=f"orderview:{order_id}",
    )]]
    if payment_available:
        rows.append([InlineKeyboardButton(
            text=tr(language, "pay_now"), callback_data=f"payorder:{order_id}"
        )])
    if any(
        len(button.callback_data.encode("utf-8")) > 64
        for row in rows for button in row if button.callback_data
    ):
        raise ValueError("Telegram order action callback exceeds 64 bytes")
    return InlineKeyboardMarkup(inline_keyboard=rows)


def order_detail_keyboard(
    language: str,
    *,
    order_id: str | None = None,
    payment_available: bool = False,
    discount_available: bool = False,
) -> InlineKeyboardMarkup:
    rows = []
    if order_id and discount_available:
        rows.append([InlineKeyboardButton(
            text=tr(language, "discount_points"),
            callback_data=f"redeemdiscount:{order_id}",
        )])
    if order_id and payment_available:
        rows.append([InlineKeyboardButton(
            text=tr(language, "pay_now"), callback_data=f"payorder:{order_id}"
        )])
    rows.append([InlineKeyboardButton(
        text=tr(language, "order_back"), callback_data="menu:orders"
    )])
    if any(
        len(button.callback_data.encode("utf-8")) > 64
        for row in rows for button in row if button.callback_data
    ):
        raise ValueError("Telegram order action callback exceeds 64 bytes")
    return InlineKeyboardMarkup(inline_keyboard=rows)


def order_detail_text(order: dict[str, Any], language: str) -> str:
    order_id = str(order["id"])
    destination = "Worldwide" if order["destination_country"] == "WW" else order["destination_country"]
    delivery_status = order.get("delivery_status", "manual_review")
    delivery_label = tr(language, f"delivery_{delivery_status}")
    order_status = tr(language, f"order_status_{str(order['status']).lower()}")
    payment_status = tr(language, f"payment_status_{str(order['payment_status']).lower()}")
    lines = [
        tr(language, "order_detail_header").format(order_id=order_id[:8]),
        f'{tr(language, "order_sku")}: {order["product_sku"]}',
        f'{tr(language, "order_destination")}: {destination}',
        f'{tr(language, "order_total")}: {format_minor_units(order["amount_minor"])} {order["currency"]}',
        f'{tr(language, "order_status")}: {order_status}',
        f'{tr(language, "order_payment")}: {payment_status}',
        f'{tr(language, "order_delivery")}: {delivery_label}',
        "",
        tr(language, "order_timeline"),
    ]
    timeline = order.get("timeline") or []
    if not timeline:
        lines.append(tr(language, "order_event_line").format(
            status=order["status"], timestamp="—"
        ))
    else:
        for event in timeline[:20]:
            timestamp = (event.get("created_at") or "—").replace("T", " ")[:25]
            lines.append(tr(language, "order_event_line").format(
                status=event["status"], timestamp=timestamp
            ))
    return "\n".join(lines)
