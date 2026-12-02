"""Publica no Instagram (@vorven.digital) os itens de agenda.json cujo horário já chegou.

Roda no GitHub Actions a cada 15 minutos. Usa a API oficial do Instagram (login do Instagram).
Variáveis de ambiente:
  IG_TOKEN    chave de acesso (segredo do GitHub, nunca no código)
  MIDIA_URL   endereço público desta pasta (GitHub Pages), ex.: https://usuario.github.io/vorven-posts
Uso local:
  python publicar.py --teste        confere a chave e mostra a conta
  python publicar.py --lista        mostra o que já foi e o que falta publicar
  python publicar.py --agora ID     publica um item agora (ignora o horário)
"""
import datetime, json, os, pathlib, sys, time, urllib.error, urllib.parse, urllib.request

AQUI = pathlib.Path(__file__).resolve().parent
# Funciona com os dois tipos de chave da Meta:
#  - login do Instagram (chave começa com "IG"): graph.instagram.com, conta = "me"
#  - login do Facebook (chave começa com "EAA"): graph.facebook.com, conta = IG_USER_ID (id da conta profissional)
_TOKEN = os.environ.get("IG_TOKEN", "")
VIA_FACEBOOK = _TOKEN.startswith("EAA")
API = "https://graph.facebook.com/v21.0" if VIA_FACEBOOK else "https://graph.instagram.com/v21.0"
CONTA = os.environ.get("IG_USER_ID") or "me"
BRT = datetime.timezone(datetime.timedelta(hours=-3))
JANELA_H = 6  # não publica itens atrasados mais de 6 h (evita postar coisa velha de uma vez)


def chamar(metodo, caminho, **params):
    params["access_token"] = os.environ["IG_TOKEN"]
    dados = urllib.parse.urlencode(params).encode()
    url = f"{API}/{caminho}"
    req = urllib.request.Request(url + ("" if metodo == "POST" else "?" + dados.decode()),
                                 data=dados if metodo == "POST" else None, method=metodo)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        corpo = e.read().decode(errors="replace")
        try:
            err = json.loads(corpo)["error"]
            msg = err.get("message", corpo)
            extras = {k: err[k] for k in ("type", "code", "error_subcode", "error_user_title", "error_user_msg") if k in err}
            if extras:
                msg += f" {extras}"
        except Exception:
            msg = corpo
        raise RuntimeError(f"API {e.code}: {msg}") from None


def esperar_pronto(container, limite=300):
    inicio = time.time()
    while time.time() - inicio < limite:
        st = chamar("GET", container, fields="status_code,status").get("status_code")
        if st == "FINISHED":
            return
        if st in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"processamento do vídeo falhou ({st})")
        time.sleep(8)
    raise RuntimeError("o Instagram demorou demais para processar o vídeo")


def publicar(item):
    base = os.environ["MIDIA_URL"].rstrip("/")
    url = lambda rel: f"{base}/{rel}"
    if item["tipo"] == "reels":
        base_reels = dict(media_type="REELS", video_url=url(item["video"]), cover_url=url(item["capa"]), caption=item["legenda"])
        c = None
        if item.get("teste"):
            # Reels de teste: aparece primeiro só para quem NÃO segue a conta; vai para os seguidores sozinho se for bem
            try:
                c = chamar("POST", f"{CONTA}/media", **base_reels,
                           trial_params=json.dumps({"graduation_strategy": "SS_PERFORMANCE"}))["id"]
                item["_teste_ok"] = True
            except RuntimeError as e:
                print(f"  ! Reels de teste recusado ({e}); publicando como Reels normal")
        if c is None:
            c = chamar("POST", f"{CONTA}/media", **base_reels, share_to_feed="true")["id"]
        esperar_pronto(c)
    elif item["tipo"] == "carrossel":
        filhos = [chamar("POST", f"{CONTA}/media", image_url=url(img), is_carousel_item="true")["id"] for img in item["imagens"]]
        for f in filhos:
            esperar_pronto(f, 120)
        c = chamar("POST", f"{CONTA}/media", media_type="CAROUSEL", children=",".join(filhos), caption=item["legenda"])["id"]
        esperar_pronto(c, 120)
    elif item["tipo"] == "story":
        c = chamar("POST", f"{CONTA}/media", media_type="STORIES", image_url=url(item["imagem"]))["id"]
        esperar_pronto(c, 120)
    else:
        raise RuntimeError(f"tipo desconhecido: {item['tipo']}")
    return chamar("POST", f"{CONTA}/media_publish", creation_id=c)["id"]


def main():
    agenda = json.loads((AQUI / "agenda.json").read_text(encoding="utf-8"))
    reg_f = AQUI / "publicados.json"
    reg = json.loads(reg_f.read_text(encoding="utf-8")) if reg_f.exists() else {}
    agora = datetime.datetime.now(BRT)
    args = sys.argv[1:]

    if args[:1] == ["--teste"]:
        if VIA_FACEBOOK and CONTA == "me":
            # chave do Facebook sem id: lista as contas do Instagram ligadas às Páginas, para achar o IG_USER_ID
            pags = chamar("GET", "me/accounts", fields="name,instagram_business_account{id,username}").get("data", [])
            for p in pags:
                ig = p.get("instagram_business_account")
                print(f"Página {p['name']}: " + (f"Instagram @{ig['username']} → IG_USER_ID = {ig['id']}" if ig else "sem Instagram ligado"))
            if not pags:
                print("Nenhuma Página do Facebook encontrada nesta chave.")
            return
        eu = chamar("GET", CONTA, fields="username" if VIA_FACEBOOK else "user_id,username,account_type")
        print(f"Conectado como @{eu.get('username')} via {'Facebook' if VIA_FACEBOOK else 'Instagram'}")
        if VIA_FACEBOOK:
            info = chamar("GET", "debug_token", input_token=os.environ["IG_TOKEN"]).get("data", {})
            exp = info.get("expires_at") or info.get("data_access_expires_at")
            if exp:
                quando = datetime.datetime.fromtimestamp(exp, BRT)
                print(f"A chave vence em {quando:%d/%m/%Y %H:%M} (horário de Brasília)")
            else:
                print("A chave não tem data de vencimento informada")
            perms = ", ".join(sorted(info.get("scopes", [])))
            print(f"Permissões: {perms}")
        return
    if args[:1] == ["--lista"]:
        for i in agenda:
            r = reg.get(i["id"], {})
            estado = "✓ publicado" if r.get("ok") else ("✗ " + r.get("erro", "")[:60] if r else "· aguardando")
            print(f"{i['quando'][:16].replace('T', ' ')}  {i['tipo']:9} {estado:30} {i['titulo']}")
        return

    forcar = args[1] if args[:1] == ["--agora"] and len(args) > 1 else None
    falhou = False
    for item in agenda:
        r = reg.get(item["id"], {})
        if r.get("ok") or r.get("manual"):
            continue
        quando = datetime.datetime.fromisoformat(item["quando"])
        if forcar:
            if item["id"] != forcar:
                continue
        elif not (quando <= agora <= quando + datetime.timedelta(hours=JANELA_H)):
            continue
        if r.get("tentativas", 0) >= 3 and not forcar:
            continue
        print(f"Publicando {item['id']} ({item['titulo']})…")
        try:
            mid = publicar(item)
            reg[item["id"]] = {"ok": True, "media_id": mid, "em": datetime.datetime.now(BRT).isoformat(timespec="minutes")}
            if item.get("_teste_ok"):
                reg[item["id"]]["teste"] = True
            print(f"  ✓ publicado (media {mid})")
        except Exception as e:
            falhou = True
            reg[item["id"]] = {"ok": False, "erro": str(e), "tentativas": r.get("tentativas", 0) + 1}
            print(f"  ✗ {e}")
        reg_f.write_text(json.dumps(reg, ensure_ascii=False, indent=1), encoding="utf-8")
    if falhou:
        sys.exit(1)  # deixa a execução vermelha no GitHub para avisar


if __name__ == "__main__":
    main()
