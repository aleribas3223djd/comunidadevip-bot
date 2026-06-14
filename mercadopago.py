import httpx
import os
import uuid

MP_ACCESS_TOKEN = os.getenv("MP_ACCESS_TOKEN")
WEBHOOK_URL     = os.getenv("WEBHOOK_URL", "")


async def criar_pagamento_pix(
    plano_nome: str,
    valor: float,
    user_id: int,
    user_nome: str
) -> dict:

    nome_split = user_nome.strip().split()
    primeiro   = nome_split[0]
    sobrenome  = " ".join(nome_split[1:]) if len(nome_split) > 1 else "."

    headers = {
        "Authorization": f"Bearer {MP_ACCESS_TOKEN}",
        "Content-Type": "application/json",
        "X-Idempotency-Key": str(uuid.uuid4())
    }

    payload = {
        "transaction_amount": float(valor),
        "description": f"Comunidade VIP - {plano_nome}",
        "payment_method_id": "pix",
        "external_reference": str(user_id),
        "payer": {
            "email": f"cliente{user_id}@comunidadevip.com",
            "first_name": primeiro,
            "last_name": sobrenome,
        }
    }

    # Webhook configurado apenas em produção (Railway)
    # if WEBHOOK_URL:
    #     payload["notification_url"] = f"{WEBHOOK_URL}/webhook/mp"

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(
            "https://api.mercadopago.com/v1/payments",
            headers=headers,
            json=payload
        )

        if resp.status_code != 201:
            raise Exception(f"MP erro {resp.status_code}: {resp.text}")

        data = resp.json()

    pix_info = data.get("point_of_interaction", {}).get("transaction_data", {})

    return {
        "payment_id": data["id"],
        "status": data["status"],
        "qr_code": pix_info.get("qr_code", ""),
        "qr_code_base64": pix_info.get("qr_code_base64", ""),
        "ticket_url": pix_info.get("ticket_url", "")
    }


async def verificar_status(payment_id: int) -> str:
    headers = {"Authorization": f"Bearer {MP_ACCESS_TOKEN}"}
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.get(
            f"https://api.mercadopago.com/v1/payments/{payment_id}",
            headers=headers
        )
        return resp.json().get("status", "pending")
