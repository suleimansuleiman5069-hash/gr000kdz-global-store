import asyncio
import logging
import secrets
from uuid import UUID

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select

from app.core.config import settings
from app.core.database import get_session_factory
from app.core.models import Order, TelegramUser
from app.modules.loyalty.service import (
    ensure_referral_code,
    loyalty_summary,
    register_referral,
    request_redemption,
    submit_agent_application,
)
from app.modules.orders.telegram_service import (
    TelegramCustomerSuspended,
    TelegramOrderConflict,
    TelegramProductUnavailable,
    create_telegram_unpaid_order,
    get_telegram_order_detail,
)
from app.modules.payments.service import create_invoice_for_order
from app.modules.products.service import (
    PRODUCT_TYPES,
    customer_product_type,
    get_customer_product_by_id,
    list_customer_countries,
    list_customer_products,
    normalize_country_code,
)
from app.modules.support.service import (
    SupportError,
    add_customer_ticket_message,
    create_customer_ticket,
    get_support_ticket,
)
from app.modules.users.service import upsert_telegram_user
from app.telegram_ui import (
    PAGE_SIZE,
    account_profile_text,
    category_from_token,
    category_keyboard,
    category_page_title,
    clamp_page,
    country_keyboard,
    format_minor_units,
    invoice_link_keyboard,
    language_for,
    main_menu_keyboard,
    order_created_keyboard,
    order_detail_keyboard,
    order_detail_text,
    order_history_keyboard,
    order_history_text,
    product_detail_keyboard,
    product_detail_text,
    product_list_keyboard,
    rewards_keyboard,
    rewards_text,
    tr,
)

dp = Dispatcher()
logger = logging.getLogger(__name__)


def _country_from_token(token: str) -> str | None:
    return normalize_country_code(token)


def _payments_label(language: str) -> str:
    labels = {
        "en": ("configured", "disabled"),
        "ar": ("مهيأ", "معطل"),
        "fr": ("configuré", "désactivé"),
    }
    configured, disabled = labels.get(language, labels["en"])
    return configured if settings.payments_ready else disabled


async def _published_categories(destination_country: str | None = None) -> list[str]:
    factory = get_session_factory()
    async with factory() as session:
        products = await list_customer_products(
            session, destination_country=destination_country
        )
        return sorted({customer_product_type(product) for product in products})


async def _show_destinations(message: Message, language: str, page: int = 0) -> None:
    factory = get_session_factory()
    async with factory() as session:
        countries = await list_customer_countries(session)
    await message.answer(
        tr(language, "destination_prompt"),
        reply_markup=country_keyboard(countries, language, page),
    )


async def _show_categories(
    message: Message,
    language: str,
    destination_country: str | None = None,
    *,
    edit: bool = False,
) -> None:
    categories = await _published_categories(destination_country)
    text = tr(language, "categories")
    markup = category_keyboard(categories, language, destination_country)
    if edit:
        await message.edit_text(text, reply_markup=markup)
    else:
        await message.answer(text, reply_markup=markup)


@dp.message(CommandStart())
async def start(message: Message) -> None:
    telegram_user = message.from_user
    if telegram_user is None:
        return
    factory = get_session_factory()
    start_payload = ""
    if message.text:
        parts = message.text.split(maxsplit=1)
        if len(parts) == 2:
            start_payload = parts[1].strip()
    async with factory() as session, session.begin():
        await upsert_telegram_user(
            session,
            telegram_id=telegram_user.id,
            username=telegram_user.username,
        )
        await ensure_referral_code(session, telegram_user.id)
        if start_payload.startswith("ref_"):
            await register_referral(
                session,
                referred_telegram_id=telegram_user.id,
                referral_code=start_payload[4:],
            )
    language = language_for(telegram_user.language_code)
    await message.answer(
        tr(language, "welcome"),
        reply_markup=main_menu_keyboard(language),
    )


@dp.message(Command("catalog"))
async def catalog(message: Message) -> None:
    language = language_for(message.from_user.language_code if message.from_user else None)
    await _show_destinations(message, language)


@dp.callback_query(F.data == "menu:destination")
async def menu_destination(callback: CallbackQuery) -> None:
    language = language_for(callback.from_user.language_code)
    factory = get_session_factory()
    async with factory() as session:
        countries = await list_customer_countries(session)
    if callback.message is not None:
        await callback.message.edit_text(
            tr(language, "destination_prompt"),
            reply_markup=country_keyboard(countries, language),
        )
    await callback.answer()


@dp.callback_query(F.data.startswith("countries:"))
async def destination_country_page(callback: CallbackQuery) -> None:
    language = language_for(callback.from_user.language_code)
    try:
        page = int((callback.data or "").split(":", maxsplit=1)[1])
        if page < 0 or page > 100:
            raise ValueError("invalid country page")
    except (ValueError, IndexError):
        await callback.answer("Invalid destination page.", show_alert=True)
        return

    factory = get_session_factory()
    async with factory() as session:
        countries = await list_customer_countries(session)
    if callback.message is not None:
        await callback.message.edit_text(
            tr(language, "destination_prompt"),
            reply_markup=country_keyboard(countries, language, page),
        )
    await callback.answer()


@dp.callback_query(F.data.startswith("country:"))
async def select_destination_country(callback: CallbackQuery) -> None:
    language = language_for(callback.from_user.language_code)
    try:
        token = (callback.data or "").split(":", maxsplit=1)[1]
        country = _country_from_token(token)
    except (ValueError, IndexError):
        await callback.answer("Invalid destination country.", show_alert=True)
        return
    if callback.message is not None:
        await _show_categories(
            callback.message, language, country, edit=True
        )
    await callback.answer()


@dp.callback_query(F.data.startswith("catalog:home"))
async def catalog_home(callback: CallbackQuery) -> None:
    language = language_for(callback.from_user.language_code)
    parts = (callback.data or "").split(":", maxsplit=2)
    token = parts[2] if len(parts) == 3 else None
    if callback.message is not None:
        if token is None:
            factory = get_session_factory()
            async with factory() as session:
                countries = await list_customer_countries(session)
            await callback.message.edit_text(
                tr(language, "destination_prompt"),
                reply_markup=country_keyboard(countries, language),
            )
        else:
            try:
                country = _country_from_token(token)
            except ValueError:
                await callback.answer("Invalid destination country.", show_alert=True)
                return
            await _show_categories(callback.message, language, country, edit=True)
    await callback.answer()


@dp.callback_query(F.data.startswith("category:"))
async def category_page(callback: CallbackQuery) -> None:
    language = language_for(callback.from_user.language_code)
    try:
        _, raw_category, raw_page, token = (callback.data or "").split(":", maxsplit=3)
        category = category_from_token(raw_category)
        requested_page = int(raw_page)
        country = _country_from_token(token)
        if category is None or (category != "all" and category not in PRODUCT_TYPES):
            raise ValueError("invalid category")
        if requested_page < 0 or requested_page > 100_000:
            raise ValueError("invalid page")
    except (ValueError, IndexError):
        await callback.answer("Invalid catalog navigation.", show_alert=True)
        return

    factory = get_session_factory()
    async with factory() as session:
        products = await list_customer_products(
            session,
            destination_country=country,
            product_type=None if category == "all" else category,
        )
        total = len(products)
        page = clamp_page(requested_page, total)
        selected_products = products[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]

    if callback.message is not None:
        await callback.message.edit_text(
            tr(language, "empty") if not selected_products else category_page_title(category, page, language),
            reply_markup=product_list_keyboard(
                selected_products, language, category, page, total, country
            ),
        )
    await callback.answer()


@dp.callback_query(F.data.startswith("product:"))
async def product_detail(callback: CallbackQuery) -> None:
    language = language_for(callback.from_user.language_code)
    try:
        _, raw_product_id, raw_return_category, raw_page, token = (
            (callback.data or "").split(":", maxsplit=4)
        )
        return_category = category_from_token(raw_return_category)
        product_id = UUID(raw_product_id)
        return_page = int(raw_page)
        country = _country_from_token(token)
        if return_category is None or (return_category != "all" and return_category not in PRODUCT_TYPES):
            raise ValueError("invalid return category")
        if return_page < 0 or return_page > 100_000:
            raise ValueError("invalid return page")
    except (ValueError, IndexError):
        await callback.answer("Invalid product reference.", show_alert=True)
        return

    factory = get_session_factory()
    async with factory() as session:
        product = await get_customer_product_by_id(
            session, product_id, destination_country=country
        )

    if product is None:
        await callback.answer(tr(language, "product_missing"), show_alert=True)
        return

    if callback.message is not None:
        await callback.message.edit_text(
            product_detail_text(product, language),
            reply_markup=product_detail_keyboard(
                language,
                return_category,
                return_page,
                country,
                product_id=str(product.id),
                request_token=secrets.token_urlsafe(13) if country is not None else None,
            ),
        )
    await callback.answer()


@dp.callback_query(F.data.startswith("order:"))
async def create_telegram_order(callback: CallbackQuery) -> None:
    language = language_for(callback.from_user.language_code)
    try:
        _, raw_product_id, raw_country, request_token = (
            (callback.data or "").split(":", maxsplit=3)
        )
        product_id = UUID(raw_product_id)
        country = _country_from_token(raw_country)
        if country is None:
            raise ValueError("A concrete destination country is required")
        if not 12 <= len(request_token) <= 24:
            raise ValueError("Invalid order request token")
    except (ValueError, IndexError):
        await callback.answer("Invalid order request.", show_alert=True)
        return

    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            order = await create_telegram_unpaid_order(
                session,
                telegram_id=callback.from_user.id,
                username=callback.from_user.username,
                product_id=product_id,
                destination_country=country,
                request_token=request_token,
            )
    except TelegramProductUnavailable:
        await callback.answer(tr(language, "order_unavailable"), show_alert=True)
        return
    except TelegramOrderConflict:
        await callback.answer(tr(language, "order_conflict"), show_alert=True)
        return
    except TelegramCustomerSuspended:
        await callback.answer("Account suspended. Contact support for a review.", show_alert=True)
        return
    except ValueError:
        await callback.answer("Invalid order request.", show_alert=True)
        return

    await callback.answer(tr(language, "order_created"))
    if callback.message is not None:
        await callback.message.answer(
            f"{tr(language, 'order_created')}\n"
            + tr(language, "order_created_detail").format(
                order_id=order["id"][:8],
                status=order["status"],
                amount=format_minor_units(order["amount_minor"]),
                currency=order["currency"],
            ),
            reply_markup=order_created_keyboard(
                order["id"], order["status"], language,
                payment_available=settings.payments_ready,
            ),
        )


@dp.callback_query(F.data == "menu:orders")
async def menu_orders(callback: CallbackQuery) -> None:
    language = language_for(callback.from_user.language_code)
    factory = get_session_factory()
    async with factory() as session:
        orders = (await session.scalars(
            select(Order)
            .where(Order.telegram_id == callback.from_user.id)
            .order_by(Order.created_at.desc(), Order.id.desc())
            .limit(10)
        )).all()

    if callback.message is not None:
        await callback.message.edit_text(
            order_history_text(orders, language),
            reply_markup=order_history_keyboard(orders, language),
        )
    await callback.answer()


@dp.callback_query(F.data == "menu:home")
async def menu_home(callback: CallbackQuery) -> None:
    language = language_for(callback.from_user.language_code)
    if callback.message is not None:
        await callback.message.edit_text(
            tr(language, "welcome"),
            reply_markup=main_menu_keyboard(language),
        )
    await callback.answer()


@dp.callback_query(F.data.startswith("orderview:"))
async def order_detail(callback: CallbackQuery) -> None:
    language = language_for(callback.from_user.language_code)
    try:
        order_id = UUID((callback.data or "").split(":", maxsplit=1)[1])
    except (ValueError, IndexError):
        await callback.answer(tr(language, "order_not_found"), show_alert=True)
        return

    factory = get_session_factory()
    async with factory() as session, session.begin():
        order = await get_telegram_order_detail(
            session, telegram_id=callback.from_user.id, order_id=order_id
        )
        summary = await loyalty_summary(session, callback.from_user.id) if order else None

    if order is None:
        await callback.answer(tr(language, "order_not_found"), show_alert=True)
        return
    invoice_state = order.get("invoice_creation_state")
    payment_available = (
        settings.payments_ready
        and order["payment_status"] in ("unpaid", "pending")
        and invoice_state not in ("creating", "unknown")
    )
    discount_available = (
        bool(summary and summary["points"] > 0)
        and order["payment_status"] in ("unpaid", "pending")
        and invoice_state not in ("creating", "unknown", "ready")
        and order["amount_minor"] > 500
    )
    if callback.message is not None:
        await callback.message.edit_text(
            order_detail_text(order, language),
            reply_markup=order_detail_keyboard(
                language,
                order_id=str(order_id),
                payment_available=payment_available,
                discount_available=discount_available,
            ),
        )
    await callback.answer()


@dp.callback_query(F.data.startswith("payorder:"))
async def pay_order(callback: CallbackQuery) -> None:
    language = language_for(callback.from_user.language_code)
    try:
        order_id = UUID((callback.data or "").split(":", maxsplit=1)[1])
    except (ValueError, IndexError):
        await callback.answer(tr(language, "invoice_error"), show_alert=True)
        return
    if not settings.payments_ready:
        await callback.answer(tr(language, "invoice_error"), show_alert=True)
        return
    await callback.answer()
    factory = get_session_factory()
    try:
        async with factory() as session:
            invoice = await create_invoice_for_order(
                session, order_id=order_id, telegram_id=callback.from_user.id
            )
    except Exception:
        logger.exception("Telegram checkout failed for customer order")
        if callback.message is not None:
            await callback.message.answer(tr(language, "invoice_error"))
        return
    if callback.message is not None:
        await callback.message.answer(
            f"Order {str(order_id)[:8]} · {invoice['payment_status']}",
            reply_markup=invoice_link_keyboard(invoice["invoice_url"], language),
        )


@dp.callback_query(F.data == "menu:rewards")
async def menu_rewards(callback: CallbackQuery) -> None:
    language = language_for(callback.from_user.language_code)
    factory = get_session_factory()
    async with factory() as session, session.begin():
        summary = await loyalty_summary(session, callback.from_user.id)
    if callback.message is not None:
        await callback.message.edit_text(
            rewards_text(summary, language),
            reply_markup=rewards_keyboard(language),
        )
    await callback.answer()


@dp.callback_query(F.data.in_({"reward:credit", "reward:usdt"}))
async def redeem_reward(callback: CallbackQuery) -> None:
    language = language_for(callback.from_user.language_code)
    reward_type = "programming_credit" if callback.data == "reward:credit" else "usdt"
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            summary = await loyalty_summary(session, callback.from_user.id)
            points = summary["points"]
            if points <= 0 or (reward_type == "usdt" and points < 30):
                raise ValueError("insufficient_points")
            await request_redemption(
                session,
                telegram_id=callback.from_user.id,
                reward_type=reward_type,
                points=points,
                idempotency_key=f"telegram:{callback.from_user.id}:{callback.id}",
            )
    except ValueError:
        await callback.answer(tr(language, "redemption_failed"), show_alert=True)
        return
    if callback.message is not None:
        await callback.message.answer(tr(language, "redemption_submitted"))
    await callback.answer()


@dp.callback_query(F.data.startswith("redeemdiscount:"))
async def redeem_order_discount(callback: CallbackQuery) -> None:
    language = language_for(callback.from_user.language_code)
    try:
        order_id = UUID((callback.data or "").split(":", maxsplit=1)[1])
    except (ValueError, IndexError):
        await callback.answer(tr(language, "redemption_failed"), show_alert=True)
        return
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            order = await session.scalar(
                select(Order).where(
                    Order.id == order_id,
                    Order.telegram_id == callback.from_user.id,
                )
            )
            summary = await loyalty_summary(session, callback.from_user.id)
            if order is None:
                raise ValueError("order_not_found")
            max_points = max(0, (order.amount_minor - 500) // 150)
            points = min(summary["points"], max_points)
            if points <= 0:
                raise ValueError("no_discount_available")
            await request_redemption(
                session,
                telegram_id=callback.from_user.id,
                reward_type="discount",
                points=points,
                idempotency_key=f"telegram:{callback.from_user.id}:{callback.id}",
                order_id=order_id,
            )
            new_total = order.amount_minor
    except ValueError:
        await callback.answer(tr(language, "redemption_failed"), show_alert=True)
        return
    if callback.message is not None:
        await callback.message.answer(
            tr(language, "discount_applied").format(
                amount=format_minor_units(new_total), currency="USD"
            )
        )
    await callback.answer()


@dp.callback_query(F.data == "agent:apply")
async def apply_agent(callback: CallbackQuery) -> None:
    language = language_for(callback.from_user.language_code)
    factory = get_session_factory()
    async with factory() as session, session.begin():
        await submit_agent_application(session, telegram_id=callback.from_user.id)
    if callback.message is not None:
        await callback.message.answer(tr(language, "agent_submitted"))
    await callback.answer()


@dp.callback_query(F.data == "menu:account")
async def menu_account(callback: CallbackQuery) -> None:
    language = language_for(callback.from_user.language_code)
    factory = get_session_factory()
    async with factory() as session:
        profile = await session.scalar(
            select(TelegramUser).where(
                TelegramUser.telegram_id == callback.from_user.id
            )
        )

    if callback.message is not None:
        if profile is None:
            response_text = tr(language, "account_unavailable")
        else:
            response_text = account_profile_text(
                profile.telegram_id, profile.username, language
            )
        await callback.message.edit_text(
            response_text,
            reply_markup=main_menu_keyboard(language),
        )
    await callback.answer()


@dp.callback_query(F.data == "menu:status")
async def menu_status(callback: CallbackQuery) -> None:
    language = language_for(callback.from_user.language_code)
    if callback.message is not None:
        await callback.message.edit_text(
            tr(language, "status_text").format(
                payments=_payments_label(language)
            ),
            reply_markup=main_menu_keyboard(language),
        )
    await callback.answer()


@dp.callback_query(F.data == "menu:support")
async def menu_support(callback: CallbackQuery) -> None:
    language = language_for(callback.from_user.language_code)
    if callback.message is not None:
        await callback.message.edit_text(
            tr(language, "support_text"),
            reply_markup=main_menu_keyboard(language),
        )
    await callback.answer()


@dp.message(Command("status"))
async def status(message: Message) -> None:
    language = language_for(message.from_user.language_code if message.from_user else None)
    await message.answer(
        tr(language, "status_text").format(
            payments=_payments_label(language)
        ),
        reply_markup=main_menu_keyboard(language),
    )


@dp.message(Command("support"))
async def support(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer(
            "To open a support ticket, send /support followed by your message.\n"
            "لفتح تذكرة دعم، أرسل /support ثم اكتب مشكلتك.\n"
            "Pour ouvrir un ticket, envoyez /support suivi de votre message."
        )
        return
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            ticket = await create_customer_ticket(
                session, telegram_id=message.from_user.id, body=parts[1]
            )
    except SupportError as exc:
        await message.answer(str(exc))
        return
    await message.answer(
        f"Your support ticket was created: {ticket.id}\n"
        f"تم إنشاء تذكرة الدعم: {ticket.id}\n"
        f"Votre ticket d'assistance a été créé : {ticket.id}\n"
        "Use /support-reply TICKET_UUID MESSAGE to add details."
    )


@dp.message(Command("support-ticket"))
async def support_ticket_detail(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Format: /support-ticket TICKET_UUID")
        return
    try:
        ticket_id = UUID(parts[1])
    except ValueError:
        await message.answer("Invalid ticket UUID.")
        return
    factory = get_session_factory()
    async with factory() as session:
        result = await get_support_ticket(
            session, ticket_id=ticket_id, telegram_id=message.from_user.id
        )
    if result is None:
        await message.answer("Ticket was not found for this Telegram account.")
        return
    ticket, messages = result
    lines = [
        f"{item.sender_type}: {item.body[:500]}" for item in messages[-10:]
    ]
    response = (
        f"Ticket: {ticket.id}\nStatus: {ticket.status}\nPriority: {ticket.priority}\n\n"
        + ("\n".join(lines) if lines else "No messages.")
    )
    await message.answer(response[:3900])


@dp.message(Command("support-reply"))
async def support_reply(message: Message) -> None:
    if message.from_user is None or message.chat.type != "private":
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3:
        await message.answer("Format: /support-reply TICKET_UUID MESSAGE")
        return
    try:
        ticket_id = UUID(parts[1])
    except ValueError:
        await message.answer("Invalid ticket UUID.")
        return
    factory = get_session_factory()
    try:
        async with factory() as session, session.begin():
            await add_customer_ticket_message(
                session,
                telegram_id=message.from_user.id,
                ticket_id=ticket_id,
                body=parts[2],
            )
    except SupportError as exc:
        await message.answer(str(exc))
        return
    await message.answer("Your message was added to the support ticket.")


async def main() -> None:
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is required to start the bot")
    bot = Bot(token=settings.telegram_bot_token)
    await dp.start_polling(bot)


if __name__ == "__main__":
    logging.basicConfig(level=settings.log_level)
    asyncio.run(main())
