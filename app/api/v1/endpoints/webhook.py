from fastapi import APIRouter, Request, HTTPException, Query
from fastapi.responses import PlainTextResponse
from app.core.auth import verify_waba_signature
from app.core.config import settings
import structlog

logger = structlog.get_logger()

router = APIRouter()


@router.get("/whatsapp")
async def verify_webhook(
    hub_mode: str = Query(alias="hub.mode"),
    hub_challenge: str = Query(alias="hub.challenge"),
    hub_verify_token: str = Query(alias="hub.verify_token"),
):
    """
    Meta WABA webhook verification handshake.
    Called once when you register the webhook URL in Meta Business Manager.
    """
    if hub_mode == "subscribe" and hub_verify_token == settings.waba_verify_token:
        logger.info("waba_webhook_verified")
        return PlainTextResponse(hub_challenge)
    raise HTTPException(status_code=403, detail="Webhook verification failed.")


@router.post("/whatsapp")
async def receive_whatsapp(request: Request):
    """
    Inbound WhatsApp messages from Meta WABA.
    Verifies X-Hub-Signature-256, parses command, routes to handler.

    Commands supported:
    - "Apply" / "1"  → approve queued match
    - "Skip" / "2"   → skip queued match
    - "Pause"        → pause agent
    - "Resume"       → resume agent
    - "Status"       → return current tracker summary
    - "Stop"         → DPDP opt-out from WhatsApp alerts
    """
    body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256", "")

    if not verify_waba_signature(body, signature):
        logger.warning("waba_signature_invalid", ip=request.client.host)
        raise HTTPException(status_code=403, detail="Invalid webhook signature.")

    import json
    payload = json.loads(body)

    # Extract message from Meta's payload structure
    try:
        entry = payload["entry"][0]
        change = entry["changes"][0]
        value = change["value"]

        if "messages" not in value:
            return {"status": "no_message"}

        message = value["messages"][0]
        wa_phone = message["from"]
        msg_type = message.get("type")

        if msg_type == "text":
            text = message["text"]["body"].strip().lower()
        elif msg_type == "interactive":
            # Button reply
            text = message["interactive"]["button_reply"]["id"].lower()
        else:
            return {"status": "unsupported_message_type"}

    except (KeyError, IndexError) as e:
        logger.error("waba_payload_parse_error", error=str(e))
        return {"status": "parse_error"}

    # TODO: route to WhatsAppCommandService
    logger.info("waba_inbound", wa_phone=wa_phone[-4:], command=text)

    return {"status": "received"}
