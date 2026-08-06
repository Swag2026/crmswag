"""
Odoo connector - pulls Sale Orders via XML-RPC.

IMPORTANT (bhai read this):
Your Odoo has CUSTOM fields (Delivery Code, Is Preparing, Sync Reference, etc.)
added via Studio. Their technical names are NOT "delivery_code" etc by default -
they're usually something like x_studio_delivery_code.

To find the real technical name:
  1. Open the field in Odoo (enable Developer Mode: Settings > Activate developer mode)
  2. Hover/click the field label > "View Field Metadata" (bug icon in dev mode)
  OR
  3. Ask me for a quick script and I'll dump all fields on sale.order for you.

Until then, set the env vars below to match your actual field names -
no code change needed, just update Railway env vars.
"""
import os
import xmlrpc.client
from datetime import datetime, date as date_type
from typing import List, Dict, Any, Optional

ODOO_URL = os.getenv("ODOO_URL", "https://your-odoo-instance.odoo.com")
ODOO_DB = os.getenv("ODOO_DB", "")
ODOO_USERNAME = os.getenv("ODOO_USERNAME", "")
ODOO_API_KEY = os.getenv("ODOO_API_KEY", "")  # Odoo API key or password

# Technical field names on sale.order - override via env vars if different
FIELD_DELIVERY_CODE = os.getenv("ODOO_FIELD_DELIVERY_CODE", "x_studio_delivery_code")
FIELD_DELIVERY_ADDRESS = os.getenv("ODOO_FIELD_DELIVERY_ADDRESS", "partner_shipping_id")

# The custom "Status" pipeline value that means an order is confirmed/ready
# (from the screenshot this was "Officer Approve")
TARGET_STATE_LABEL = os.getenv("ODOO_TARGET_STATE_LABEL", "Officer Approve")


class OdooClient:
    def __init__(self):
        self.common = xmlrpc.client.ServerProxy(f"{ODOO_URL}/xmlrpc/2/common")
        self.uid = self.common.authenticate(ODOO_DB, ODOO_USERNAME, ODOO_API_KEY, {})
        if not self.uid:
            raise ConnectionError("Odoo authentication failed - check ODOO_DB / ODOO_USERNAME / ODOO_API_KEY")
        self.models = xmlrpc.client.ServerProxy(f"{ODOO_URL}/xmlrpc/2/object")
        self._delivery_code_field = None  # resolved lazily

    def _execute(self, model: str, method: str, *args, **kwargs):
        return self.models.execute_kw(
            ODOO_DB, self.uid, ODOO_API_KEY, model, method, list(args), kwargs
        )

    def get_all_fields_labeled(self, model: str = "sale.order", search_term: str = "delivery"):
        """Debug helper: list all fields on a model whose technical name or label
        contains search_term (case-insensitive). Useful for finding custom Studio fields."""
        all_fields = self._execute(model, "fields_get", [], attributes=["string", "type"])
        search_term = search_term.lower()
        return {
            name: meta for name, meta in all_fields.items()
            if search_term in name.lower() or search_term in (meta.get("string") or "").lower()
        }

    def _resolve_delivery_code_field(self) -> Optional[str]:
        """Find the real technical name of the 'Delivery Code' field by matching its
        label, so we don't rely on a guessed x_studio_* name. Cached after first call."""
        if self._delivery_code_field is not None:
            return self._delivery_code_field or None  # "" means "looked, found nothing"

        # If explicitly set via env var, trust it
        if FIELD_DELIVERY_CODE and not FIELD_DELIVERY_CODE.startswith("x_studio_delivery_code"):
            self._delivery_code_field = FIELD_DELIVERY_CODE
            return self._delivery_code_field

        try:
            all_fields = self._execute("sale.order", "fields_get", [], attributes=["string"])
        except Exception:
            self._delivery_code_field = ""
            return None

        for name, meta in all_fields.items():
            label = (meta.get("string") or "").strip().lower()
            if label == "delivery code":
                self._delivery_code_field = name
                return name

        # fallback: loose match
        for name, meta in all_fields.items():
            label = (meta.get("string") or "").strip().lower()
            if "delivery code" in label or ("delivery" in label and "code" in label):
                self._delivery_code_field = name
                return name

        self._delivery_code_field = ""  # searched, not found
        return None

    def fetch_orders_for_date(self, target_date: date_type) -> List[Dict[str, Any]]:
        """
        Pull sale.order records created/confirmed on target_date.
        Adjust the domain filter below to match exactly how you define
        "today's orders to deliver" (e.g. by order date, by a custom
        "ready to ship" checkbox, etc).
        """
        date_start = f"{target_date} 00:00:00"
        date_end = f"{target_date} 23:59:59"

        domain = [
            ("create_date", ">=", date_start),
            ("create_date", "<=", date_end),
            # Uncomment + adjust once you confirm the state field/value:
            # (self._state_field, "=", TARGET_STATE_LABEL),
        ]

        fields = [
            "id", "name", "partner_id", "partner_shipping_id",
            "create_date", "date_order", "user_id", "state",
            "amount_total", "order_line",
        ]
        # Include the custom delivery code field if we can find it on this Odoo instance
        delivery_code_field = self._resolve_delivery_code_field()
        if delivery_code_field:
            fields.append(delivery_code_field)

        orders = self._execute("sale.order", "search_read", domain, fields=fields)

        results = []
        for o in orders:
            partner_id = o.get("partner_id")
            shipping_id = o.get("partner_shipping_id") or partner_id

            customer_name = partner_id[1] if partner_id else None
            phone, address = self._get_partner_contact(shipping_id[0] if shipping_id else None)

            results.append({
                "odoo_order_id": o["id"],
                "order_number": o["name"],
                "customer_name": customer_name,
                "customer_phone": phone,
                "delivery_address": address,
                "delivery_code": (o.get(delivery_code_field) if delivery_code_field else None) or None,
                "salesperson": o["user_id"][1] if o.get("user_id") else None,
                "odoo_status": o.get("state"),
                "order_date": o.get("date_order") or o.get("create_date"),
                "cartons_qty": self._sum_qty(o.get("order_line", [])),
            })
        return results

    def _get_partner_contact(self, partner_id):
        if not partner_id:
            return None, None
        partner = self._execute(
            "res.partner", "read", [partner_id],
            fields=["phone", "mobile", "street", "street2", "city", "state_id", "country_id"]
        )
        if not partner:
            return None, None
        p = partner[0]
        phone = p.get("mobile") or p.get("phone")

        address_parts = [
            p.get("street"),
            p.get("street2"),
            p.get("city"),
            p.get("state_id")[1] if p.get("state_id") else None,
            p.get("country_id")[1] if p.get("country_id") else None,
        ]
        address = ", ".join(part for part in address_parts if part) or None
        return phone, address

    def _sum_qty(self, order_line_ids):
        if not order_line_ids:
            return 0.0
        lines = self._execute(
            "sale.order.line", "read", order_line_ids, fields=["product_uom_qty"]
        )
        return sum(l.get("product_uom_qty", 0) for l in lines)


def get_odoo_client() -> OdooClient:
    return OdooClient()
