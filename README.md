# Delivery Route Planner

Odoo se roz ke confirmed orders pull karo, apne hisaab se drag-drop karke sequence set karo,
driver assign karo, aur delivery track karo. Role-based: **admin** (full), **warehouse** (full,
no driver management), **driver** (sirf apni assigned orders).

## Kya kya hai

- `backend/` — FastAPI + PostgreSQL + JWT auth. Odoo se XML-RPC se data pull karta hai.
- `frontend/` — React (Vite). Drag-drop dispatch board (@dnd-kit).

---

## Step 1 — Odoo API access setup

1. Odoo me apna user > My Profile > Account Security > **New API Key** banao. Ye password ki
   jagah use hoga (zyada secure, revoke bhi kar sakte ho).
2. Confirm karo ki `ODOO_DB` kya hai (Odoo login page pe database name dikhta hai, ya apne
   Odoo admin se pucho).
3. **Custom field names confirm karo** — teri screenshot me "Delivery Code" jaisa custom field
   hai jo Odoo Studio se add hua hai. Iska technical name pata karne ke liye:
   - Settings > General Settings > Developer Tools > **Activate Developer Mode**
   - Sale Order form kholo > us field pe right-click ya info icon > technical name dikhega
     (kuch aisa: `x_studio_delivery_code`)
   - Ye backend `.env` me `ODOO_FIELD_DELIVERY_CODE` variable me daalna hai.

   Agar chahiye to main ek chhota script bana sakta hoon jo sale.order ke saare fields list
   kar de — bas bolna.

---

## Step 2 — Backend deploy (Railway)

1. `backend/` folder ko naye GitHub repo me push karo.
2. Railway > New Project > Deploy from GitHub repo.
3. Railway me ek **PostgreSQL** database add karo (Railway khud `DATABASE_URL` inject kar dega).
4. Environment variables set karo (Railway > Variables):
   ```
   JWT_SECRET=<kuch bhi random lamba string>
   CORS_ORIGINS=https://your-frontend.netlify.app
   ODOO_URL=https://swagtrading.odoo.com
   ODOO_DB=<tera odoo db name>
   ODOO_USERNAME=<tera odoo login email>
   ODOO_API_KEY=<step 1 wali api key>
   ODOO_FIELD_DELIVERY_CODE=<step 1 se mila technical name>
   BOOTSTRAP_ADMIN_USERNAME=admin
   BOOTSTRAP_ADMIN_PASSWORD=<pehli baar login ke liye password, baad me change kar dena>
   ```
5. Deploy hote hi backend pehli baar start hoga to admin account auto-create ho jayega
   (`BOOTSTRAP_ADMIN_USERNAME` / `BOOTSTRAP_ADMIN_PASSWORD` se).
6. `https://your-backend.up.railway.app/docs` khol ke check karo APIs chal rahi hain.

---

## Step 3 — Frontend deploy (Netlify)

1. `frontend/` folder me:
   ```
   npm install
   ```
2. `.env` banao (`.env.example` copy karke) aur `VITE_API_URL` me apna Railway backend URL daalo.
3. Build karo:
   ```
   npm run build
   ```
4. Netlify pe `dist/` folder drag-and-drop kar do (tera standard flow), ya GitHub se connect
   karke auto-deploy set karo. `netlify.toml` already SPA routing handle kar raha hai.

---

## Step 4 — Pehli baar login

1. Frontend kholo, `BOOTSTRAP_ADMIN_USERNAME` / password se login karo.
2. **Drivers** tab me jaake apne drivers add karo (naam, phone, username, password) — tune
   already choose kiya tha ki drivers khud signup nahi karenge, tu unko banayega.
3. Dispatch Board pe date select karo, **"Pull from Odoo"** dabao — aaj ke confirmed orders
   aa jayenge.
4. Drag-drop karke sequence set karo, har order pe driver assign karo.
5. Driver apne phone se login karke apni list dekhega (sirf assigned orders, uss hi sequence me),
   aur status update kar sakega (Out for delivery → Delivered).

---

## Important — abhi ye confirm karna baaki hai

Odoo connector (`backend/app/odoo_client.py`) me maine reasonable assumptions ke saath likha hai,
lekin ye 2 cheezein teri Odoo setup dekh ke exact karni padengi (dono `.env` variables se, code
change nahi karna padega):

1. **`ODOO_FIELD_DELIVERY_CODE`** — Delivery Code field ka real technical name.
2. Filter criteria — abhi ye "aaj create hue saare orders" pull karta hai. Agar sirf
   "Officer Approve" status wale hi chahiye (jaisa tune bola), to `odoo_client.py` me
   `domain` list ke andar state filter uncomment karna hoga — iske liye mujhe state field ka
   technical name aur exact value chahiye hoga (Odoo dev mode se milega, ya bata de screenshot
   ke through find karta hoon).

Bhai jab ye 2 cheezein confirm ho jayein, main turant wire kar dunga.
