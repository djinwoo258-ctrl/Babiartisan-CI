import os, sqlite3, re, time, hashlib
from datetime import datetime, timedelta
from flask import Flask, request, redirect, session, url_for, Response, jsonify

app = Flask(__name__)
def clean_env(n,d=""): return os.environ.get(n,d).replace("\n","").replace("\r","").strip()
ADMIN_PASSWORD = clean_env("ADMIN_PASSWORD","change-moi-dans-render")
app.secret_key = clean_env("SECRET_KEY","babiartisan-secret-a-changer")
WAVE = "0596003270"
DB = "babiartisan_v11.db"
login_attempts = {}

def clean_input(t,m=120): return re.sub(r'[<>`]','',str(t or "").strip())[:m]
def commission(montant): return 0 if montant < 50000 else int(montant * 0.05)

@app.after_request
def secure(r):
    r.headers['X-Frame-Options']='DENY'; r.headers['X-Content-Type-Options']='nosniff'; return r

def get_db():
    c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; return c

def init_db():
    c=get_db()
    c.execute("""CREATE TABLE IF NOT EXISTS artisans(id INTEGER PRIMARY KEY AUTOINCREMENT,
    nom TEXT,metier TEXT,ville TEXT,tel TEXT,description TEXT,dette INTEGER DEFAULT 0,
    status TEXT DEFAULT 'DISPO',rating REAL DEFAULT 4.9,date TEXT,last_pay TEXT,
    vues INTEGER DEFAULT 0,precision TEXT DEFAULT '')""")
    c.execute("CREATE TABLE IF NOT EXISTS contacts(id INTEGER PRIMARY KEY AUTOINCREMENT,artisan_id INTEGER,artisan_nom TEXT,date TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY AUTOINCREMENT,message TEXT,date TEXT,lu INTEGER DEFAULT 0)")
    c.execute("CREATE TABLE IF NOT EXISTS wallets(id INTEGER PRIMARY KEY AUTOINCREMENT,artisan_id INTEGER UNIQUE,solde INTEGER DEFAULT 0,is_blocked INTEGER DEFAULT 0,total_gagne INTEGER DEFAULT 0)")
    c.execute("CREATE TABLE IF NOT EXISTS wallet_transactions(id INTEGER PRIMARY KEY AUTOINCREMENT,artisan_id INTEGER,type TEXT,montant INTEGER,marche_montant INTEGER,reference_wave TEXT UNIQUE,date TEXT,security_hash TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS contrats(id INTEGER PRIMARY KEY AUTOINCREMENT,artisan_id INTEGER,montant INTEGER,commission INTEGER,date TEXT)")
    c.commit(); c.close()
init_db()

def check_mensuel():
    # 1000F chaque 30 jours, sinon bloque
    c=get_db()
    for a in c.execute("SELECT * FROM artisans").fetchall():
        try:
            d=datetime.strptime(a['last_pay'] or a['date'],"%d/%m/%Y")
            while datetime.now() - d > timedelta(days=30):
                d += timedelta(days=30)
                c.execute("UPDATE artisans SET dette=dette+1000,status='BLOQUE',last_pay=? WHERE id=?",(d.strftime("%d/%m/%Y"),a['id']))
                c.execute("INSERT INTO notifications(message,date) VALUES(?,?)",(f"Mensuel 1000F du pour {a['nom']}",datetime.now().strftime("%d/%m/%Y %H:%M")))
        except: pass
    c.commit(); c.close()

CSS="""
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#009e49"><link rel="manifest" href="/manifest.json">
<style>
*{margin:0;padding:0;box-sizing:border-box;font-family:system-ui,sans-serif}
body{background:#f7faf7;color:#111}
.hero{position:relative;min-height:520px;display:flex;align-items:center;padding:24px;color:#fff;overflow:hidden;background:#073d1e}
.hero img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;opacity:.45}
.hero .in{position:relative;z-index:2;max-width:800px;margin:auto;width:100%}
.badge-top{display:inline-block;background:#ff8a00;color:#fff;padding:7px 14px;border-radius:99px;font-weight:900}
.hero h1{font-size:42px;line-height:1;margin:14px 0}.hero h1 span{color:#00ff88}
.wrap{max-width:800px;margin:auto;padding:0 14px 90px}
.card{background:#fff;border-radius:22px;padding:20px;margin:16px 0;box-shadow:0 8px 30px rgba(0,0,0,.07)}
.btn{display:block;padding:17px;border-radius:15px;text-align:center;font-weight:900;text-decoration:none;border:0;width:100%;font-size:16px;cursor:pointer}
.g{background:#00b956;color:#fff}.o{background:#ff8a00;color:#fff}.b{background:#111;color:#fff}.w{background:#fff;color:#111}
input,textarea{width:100%;padding:16px;border-radius:13px;border:2px solid #e5e7eb;margin:7px 0;font-size:16px}
.chip{display:inline-block;padding:11px 15px;background:#e8f7ee;border-radius:99px;margin:4px;font-weight:800;cursor:pointer;border:0;font-size:15px}
.badge{padding:6px 11px;border-radius:99px;font-size:12px;font-weight:900}.ok{background:#dcfce7;color:#166534}.ko{background:#fee2e2;color:#991b1b}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:10px}
</style>
<script>
let deferredPrompt;
window.addEventListener('beforeinstallprompt',e=>{e.preventDefault();deferredPrompt=e;let b=document.getElementById('installBtn');if(b)b.style.display='block';});
function installApp(){if(deferredPrompt)deferredPrompt.prompt();else alert("3 points du navigateur, puis Installer l'application");}
if('serviceWorker' in navigator)navigator.serviceWorker.register('/sw.js');
function choisir(m){document.getElementById('metier').value=m;}
</script>"""

def layout(content,is_admin=False):
    if not is_admin: check_mensuel()
    hero="" if is_admin else """
    <div class="hero"><img src="https://images.unsplash.com/photo-1541888946425-d81bb19240f5?w=1200">
    <div class="in"><span class="badge-top">🇨🇮 BABIARTISAN CI</span>
    <h1>Artisan ou vendeur de matériaux ?<br><span>On t'envoie des clients.</span></h1>
    <p style="font-size:17px;margin-bottom:18px">Peintre, maçon, plombier, quincaillerie, sable, briques, ciment... Écris ton travail toi-même, dans ta ville, dans ton quartier.</p>
    <div class="grid"><a class="btn g" href="/devenir-artisan">🚀 JE VEUX DES CLIENTS</a><a class="btn w" href="#liste">🔍 TROUVER UN PRO</a></div>
    <button id="installBtn" class="btn o" style="display:none;margin-top:10px" onclick="installApp()">📱 INSTALLER L'APPLICATION</button>
    </div></div><div class="wrap">"""
    footer="" if is_admin else f"<div class='card' style='text-align:center'><a href='/declarer-contrat'><b>Artisan : déclarer un gros contrat</b></a><br><br><small>BabiArtisan CI • Wave {WAVE} • <a href='/privacy'>Confidentialité</a> • <a href='/terms'>Conditions</a></small></div></div>"
    return f"<html><head><title>BabiArtisan CI</title>{CSS}</head><body>{hero}{content}{footer}</body></html>"

@app.route('/privacy')
def privacy(): return layout(f"<div class='card'><h2>Confidentialité</h2><p>Nom, métier, ville, WhatsApp : seulement pour te mettre en contact avec des clients. On ne vend pas tes données. Suppression au {WAVE}.</p></div>")
@app.route('/terms')
def terms(): return layout("<div class='card'><h2>Conditions</h2><p>Inscription gratuite. 1 000F chaque 30 jours. Commission 5% seulement à partir de 50 000F : 50 000F = 2 500F, 100 000F = 5 000F. En dessous, gratuit. Réservé aux métiers et matériaux de construction.</p></div>")
@app.route('/manifest.json')
def manifest(): return jsonify({"name":"BabiArtisan CI","short_name":"BabiArtisan","start_url":"/","display":"standalone","background_color":"#f7faf7","theme_color":"#009e49","icons":[{"src":"/icon.png","sizes":"512x512","type":"image/png"}]})
@app.route('/sw.js')
def sw(): return Response("self.addEventListener('install',e=>self.skipWaiting());self.addEventListener('fetch',e=>{});",mimetype="application/javascript")
@app.route('/icon.png')
def icon(): return redirect("https://cdn-icons-png.flaticon.com/512/1995/1995515.png")
@app.route('/robots.txt')
def robots(): return Response("User-agent: *\nAllow: /\nDisallow: /admin",mimetype="text/plain")

@app.route('/')
def home():
    ville=clean_input(request.args.get('ville',''),60); metier=clean_input(request.args.get('metier',''),80)
    c=get_db(); arts=c.execute("SELECT * FROM artisans ORDER BY vues DESC,id DESC").fetchall(); c.close()
    if ville: arts=[a for a in arts if ville.lower() in (a['ville'] or '').lower()]
    if metier: arts=[a for a in arts if metier.lower() in (a['metier'] or '').lower()]
    html=f"<div class='card'><h2>👋 {len(arts)} pros en Côte d'Ivoire</h2><form style='display:flex;gap:8px'><input name='ville' placeholder='📍 Ville / quartier' value='{ville}'><input name='metier' placeholder='🛠️ Travail cherché' value='{metier}'><button class='btn g' style='width:90px'>🔍</button></form></div><div id='liste'></div>"
    if not arts: html+="<div class='card' style='text-align:center'><h3>Sois le premier ici !</h3><br><a class='btn o' href='/devenir-artisan'>JE M'INSCRIS GRATUIT</a></div>"
    for a in arts[:150]:
        bloque=(a['dette'] or 0)>0 or a['status']!='DISPO'
        badge="<span class='badge ko'>🔒 BLOQUÉ</span>" if bloque else f"<span class='badge ok'>✅ DISPO {a['rating']}⭐</span>"
        act=f"<div style='background:#fef2f2;padding:13px;border-radius:12px;text-align:center'><b>Bloqué : paie {a['dette']}F par Wave {WAVE}</b></div>" if bloque else f"<div class='grid'><a class='btn g' href='/contact/{a['id']}'>💬 WHATSAPP</a><a class='btn b' href='tel:{a['tel']}'>📞 APPELER</a></div>"
        html+=f"<div class='card'><div style='display:flex;justify-content:space-between;gap:8px'><b>👷 {a['nom']}</b>{badge}</div><div style='font-weight:900;margin:8px 0'>🛠️ {a['metier']} • 📍 {a['ville']}</div><p style='color:#555'>{a['description'] or ''}</p><div style='margin-top:12px'>{act}</div></div>"
    return layout(html)

@app.route('/contact/<int:id>')
def contact(id):
    c=get_db(); a=c.execute("SELECT * FROM artisans WHERE id=?",(id,)).fetchone()
    if not a: c.close(); return redirect('/')
    c.execute("UPDATE artisans SET vues=vues+1 WHERE id=?",(id,))
    c.execute("INSERT INTO contacts(artisan_id,artisan_nom,date) VALUES(?,?,?)",(id,a['nom'],datetime.now().strftime("%d/%m/%Y %H:%M")))
    c.commit(); c.close()
    tel=re.sub(r'\D','',a['tel'] or '')
    if tel.startswith('225'): tel=tel[3:]
    return redirect(f"https://wa.me/225{tel}?text=Salut, je te contacte via BabiArtisan CI pour : {a['metier']}")

@app.route('/devenir-artisan',methods=['GET','POST'])
def devenir():
    if request.method=='POST':
        if request.form.get('website'): return "Bot",400
        nom=clean_input(request.form.get('nom'),50); metier=clean_input(request.form.get('metier'),100)
        ville=clean_input(request.form.get('ville'),80); tel=clean_input(request.form.get('tel'),20); desc=clean_input(request.form.get('desc'),300)
        if not all([nom,metier,ville,tel]): return layout("<div class='card'><h3>Remplis tout.</h3><a class='btn b' href='/devenir-artisan'>Retour</a></div>")
        c=get_db()
        c.execute("INSERT INTO artisans(nom,metier,ville,tel,description,dette,status,rating,date,last_pay,vues) VALUES(?,?,?,?,?,0,'DISPO',4.9,?,?,0)",
        (nom,metier,ville,tel,desc,datetime.now().strftime("%d/%m/%Y"),datetime.now().strftime("%d/%m/%Y")))
        aid=c.lastrowid
        c.execute("INSERT OR IGNORE INTO wallets(artisan_id,solde,is_blocked,total_gagne) VALUES(?,0,0,0)",(aid,))
        c.execute("INSERT INTO notifications(message,date) VALUES(?,?)",(f"Nouvel inscrit: {nom} - {metier} - {ville}",datetime.now().strftime("%d/%m/%Y %H:%M")))
        c.commit(); c.close()
        return layout(f"<div class='card' style='text-align:center'><h1>🎉 Bienvenue {nom} !</h1><p>Tu es visible. 1 000F après 30 jours. Contrat en dessous de 50 000F = gratuit. 50 000F et plus = 5%.</p><br><a class='btn g' href='/'>VOIR MA FICHE</a></div>")
    sugg=["Peintre","Maçon","Plombier","Électricien","Menuisier","Mécanicien","Quincaillerie","Vendeur de sable","Vendeur de briques","Vendeur de ciment","Carreleur","Soudeur"]
    chips="".join([f"<button type='button' class='chip' onclick=\"choisir('{s}')\">{s}</button>" for s in sugg])
    return layout(f"""<div class="card"><h2>📝 Inscription gratuite</h2>
    <p style="color:#b45309;font-weight:800;margin:8px 0">⚠️ Seulement métiers et matériaux de construction. Pas arachide, pas chaussures, pas habits.</p>
    <form method="post"><input name="website" style="display:none">
    <b>1. Ton nom</b><input name="nom" placeholder="Ex : Koné Aziz" required>
    <b>2. Ton travail : clique ou écris toi-même</b><div>{chips}</div>
    <input id="metier" name="metier" placeholder="Écris ton travail ici" required>
    <b>3. Ta ville et ton quartier</b><input name="ville" placeholder="Ex : Bingerville, Sicogi" required>
    <b>4. Ton WhatsApp</b><input name="tel" placeholder="07 00 00 00 00" required>
    <b>5. Explique ton travail</b><textarea name="desc" rows="3" placeholder="Ex : Je peins les maisons, travail propre"></textarea>
    <button class="btn g">🚀 JE M'INSCRIS GRATUIT</button></form></div>""")

@app.route('/declarer-contrat',methods=['GET','POST'])
def declarer():
    if request.method=='POST':
        tel=re.sub(r'\D','',request.form.get('tel',''))
        try: montant=int(re.sub(r'\D','',request.form.get('montant','0')) or 0)
        except: montant=0
        c=get_db(); arts=c.execute("SELECT * FROM artisans").fetchall()
        a=next((x for x in arts if re.sub(r'\D','',x['tel'] or '').endswith(tel[-8:])),None)
        if not a: c.close(); return layout("<div class='card'><h3>Numéro introuvable. Inscris-toi d'abord.</h3><a class='btn b' href='/devenir-artisan'>S'inscrire</a></div>")
        com=commission(montant)
        c.execute("INSERT INTO contrats(artisan_id,montant,commission,date) VALUES(?,?,?,?)",(a['id'],montant,com,datetime.now().strftime("%d/%m/%Y %H:%M")))
        if com>0:
            c.execute("UPDATE artisans SET dette=dette+?,status='BLOQUE' WHERE id=?",(com,a['id']))
            c.execute("INSERT INTO notifications(message,date) VALUES(?,?)",(f"Contrat {montant}F par {a['nom']} - commission {com}F",datetime.now().strftime("%d/%m/%Y %H:%M")))
        c.commit(); c.close()
        msg="Gratuit, en dessous de 50 000F. Merci !" if com==0 else f"Commission : {com}F. Paie par Wave {WAVE}, puis l'admin te débloque."
        return layout(f"<div class='card' style='text-align:center'><h2>Contrat déclaré : {montant}F</h2><p>{msg}</p><br><a class='btn g' href='/'>Retour</a></div>")
    return layout("""<div class="card"><h2>💼 Déclarer un contrat</h2>
    <p>En dessous de 50 000F = gratuit. 50 000F = 2 500F. 100 000F = 5 000F.</p>
    <form method="post"><b>Ton WhatsApp d'inscription</b><input name="tel" required>
    <b>Montant du contrat en FCFA</b><input name="montant" placeholder="Ex : 100000" required>
    <button class="btn g">DÉCLARER</button></form></div>""")

@app.route('/admin',methods=['GET','POST'])
def admin():
    ip=request.remote_addr or "?"
    now=time.time(); login_attempts[ip]=[t for t in login_attempts.get(ip,[]) if now-t<300]
    if len(login_attempts[ip])>=10: return layout("<div class='card'><h2>Trop d'essais, attends 5 minutes.</h2></div>",True)
    if session.get('admin_logged'): return redirect(url_for('dashboard'))
    err=""
    if request.method=='POST':
        if request.form.get('password','').strip()==ADMIN_PASSWORD:
            session['admin_logged']=True; return redirect(url_for('dashboard'))
        login_attempts[ip].append(now); err="Mauvais mot de passe"
    return layout(f"<div class='card' style='max-width:420px;margin:40px auto'><h2>🔐 Admin BabiArtisan</h2><form method='post'><input type='password' name='password' required><button class='btn b'>ENTRER</button></form><p style='color:red'>{err}</p></div>",True)

@app.route('/admin/dashboard')
def dashboard():
    if not session.get('admin_logged'): return redirect(url_for('admin'))
    check_mensuel()
    q=clean_input(request.args.get('q',''),60)
    c=get_db(); arts=c.execute("SELECT * FROM artisans ORDER BY id DESC").fetchall()
    contrats=c.execute("SELECT * FROM contrats ORDER BY id DESC LIMIT 20").fetchall()
    notifs=c.execute("SELECT * FROM notifications ORDER BY id DESC LIMIT 20").fetchall(); c.close()
    total_dette=sum(a['dette'] or 0 for a in arts)
    if q: arts=[a for a in arts if q.lower() in f"{a['nom']} {a['metier']} {a['ville']}".lower()]
    html=f"<div class='card' style='background:#111;color:#fff'><h2>🔐 Admin</h2><p>{len(arts)} inscrits • Dettes à encaisser : <b style='color:#00ff88'>{total_dette}F</b></p><form><input name='q' placeholder='Chercher nom, métier, ville' value='{q}'><button class='btn g'>CHERCHER</button></form><br><div class='grid'><a class='btn w' href='/'>Voir le site</a><a class='btn o' href='/admin/logout'>Déconnexion</a></div></div>"
    html+="<div class='card'><h3>Derniers contrats</h3>"+"".join([f"<p>{x['date']} • Artisan {x['artisan_id']} • {x['montant']}F • Commission {x['commission']}F</p>" for x in contrats])+"</div>"
    html+="<div class='card'><h3>Notifications</h3>"+"".join([f"<p>{n['date']} • {n['message']}</p>" for n in notifs])+"</div>"
    for a in arts:
        html+=f"<div class='card'><b>{a['id']}. {a['nom']}</b><br>{a['metier']} • {a['ville']}<br><small>{a['tel']} • Dette : {a['dette']}F • {a['status']} • Vues {a['vues'] or 0}</small><div class='grid' style='margin-top:10px'><a class='btn g' href='/debloquer/{a['id']}'>✅ Payé / Débloquer</a><a class='btn o' href='/bloquer/{a['id']}'>🔒 Bloquer +1000F</a></div><a class='btn' style='background:#fee2e2;color:#991b1b;margin-top:8px' href='/supprimer/{a['id']}' onclick=\"return confirm('Supprimer ?')\">🗑️ Supprimer</a></div>"
    return layout(html,True)

@app.route('/debloquer/<int:id>')
def debloquer(id):
    if not session.get('admin_logged'): return redirect(url_for('admin'))
    c=get_db(); c.execute("UPDATE artisans SET dette=0,status='DISPO',last_pay=? WHERE id=?",(datetime.now().strftime("%d/%m/%Y"),id)); c.commit(); c.close(); return redirect(url_for('dashboard'))
@app.route('/bloquer/<int:id>')
def bloquer(id):
    if not session.get('admin_logged'): return redirect(url_for('admin'))
    c=get_db(); c.execute("UPDATE artisans SET dette=dette+1000,status='BLOQUE' WHERE id=?",(id,)); c.commit(); c.close(); return redirect(url_for('dashboard'))
@app.route('/supprimer/<int:id>')
def supprimer(id):
    if not session.get('admin_logged'): return redirect(url_for('admin'))
    c=get_db(); c.execute("DELETE FROM artisans WHERE id=?",(id,)); c.execute("DELETE FROM wallets WHERE artisan_id=?",(id,)); c.commit(); c.close(); return redirect(url_for('dashboard'))
@app.route('/admin/logout')
def logout(): session.pop('admin_logged',None); return redirect(url_for('admin'))

if __name__=='__main__':
    app.run(host='0.0.0.0',port=int(os.environ.get("PORT",10000)))
