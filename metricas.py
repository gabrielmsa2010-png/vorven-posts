"""Coleta as métricas dos posts publicados e grava metricas.json + METRICAS.md.

Roda junto com publicar.py no GitHub Actions, no máximo a cada 3 horas.
Visualizações, alcance, compartilhamentos e tempo de exibição precisam da permissão
instagram_manage_insights na chave. Sem ela, grava só curtidas, comentários e seguidores.

Uso: python metricas.py            (respeita o intervalo de 3 h)
     python metricas.py --agora    (coleta já)
"""
import datetime, json, pathlib, sys

from publicar import AQUI, BRT, CONTA, chamar

INTERVALO_H = 3
METRICAS = ["views", "reach", "shares", "saved", "total_interactions", "ig_reels_avg_watch_time"]


def coletar_media(mid):
    dados = {}
    try:
        info = chamar("GET", mid, fields="like_count,comments_count,media_product_type,permalink")
        dados.update({"curtidas": info.get("like_count"), "comentarios": info.get("comments_count"),
                      "link": info.get("permalink"), "formato": info.get("media_product_type")})
    except Exception as e:
        dados["erro"] = str(e)[:120]
    for m in METRICAS:
        try:
            r = chamar("GET", f"{mid}/insights", metric=m).get("data", [])
            if r:
                dados[m] = r[0]["values"][0]["value"]
        except Exception as e:
            if "permission" in str(e).lower() or "(#10)" in str(e):
                dados["sem_permissao"] = True
                break
    return dados


def main():
    arq = AQUI / "metricas.json"
    hist = json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else {"coletas": []}
    agora = datetime.datetime.now(BRT)
    if hist["coletas"] and "--agora" not in sys.argv:
        ultima = datetime.datetime.fromisoformat(hist["coletas"][-1]["em"])
        if agora - ultima < datetime.timedelta(hours=INTERVALO_H):
            print("Métricas coletadas há pouco; pulando.")
            return

    reg = json.loads((AQUI / "publicados.json").read_text(encoding="utf-8"))
    agenda = {i["id"]: i for i in json.loads((AQUI / "agenda.json").read_text(encoding="utf-8"))}
    conta = chamar("GET", CONTA, fields="followers_count,media_count")
    posts = {}
    for pid, r in reg.items():
        if not r.get("ok") or pid.startswith("story-"):
            continue
        d = coletar_media(r["media_id"])
        d.update({"titulo": agenda.get(pid, {}).get("titulo", pid), "publicado": r["em"], "teste": r.get("teste", False)})
        posts[pid] = d
    coleta = {"em": agora.isoformat(timespec="minutes"), "seguidores": conta.get("followers_count"), "posts": posts}
    hist["coletas"].append(coleta)
    arq.write_text(json.dumps(hist, ensure_ascii=False, indent=1), encoding="utf-8")
    escrever_md(hist)
    print(f"Coleta ok: {coleta['seguidores']} seguidores, {len(posts)} posts.")


def escrever_md(hist):
    c = hist["coletas"][-1]
    sem = any(p.get("sem_permissao") for p in c["posts"].values())
    linhas = [f"# Métricas @vorven.digital", "",
              f"Atualizado em {c['em'][:16].replace('T', ' ')} · **{c['seguidores']} seguidores**", ""]
    evol = [(x["em"][:10], x["seguidores"]) for x in hist["coletas"]]
    por_dia = {}
    for dia, s in evol:
        por_dia[dia] = s
    linhas.append("Seguidores por dia: " + " · ".join(f"{d[8:10]}/{d[5:7]}: {s}" for d, s in por_dia.items()))
    linhas.append("")
    if sem:
        linhas += ["> Visualizações e alcance ainda não aparecem: a chave precisa da permissão `instagram_manage_insights`.", ""]
    linhas += ["| Post | Formato | Views | Alcance | Curt. | Coment. | Compart. | Salv. | Tempo médio |",
               "|---|---|---|---|---|---|---|---|---|"]
    fmt = lambda v: "–" if v is None else str(v)
    for pid, p in sorted(c["posts"].items(), key=lambda kv: kv[1]["publicado"]):
        tempo = p.get("ig_reels_avg_watch_time")
        tempo = f"{tempo / 1000:.1f} s" if isinstance(tempo, (int, float)) else "–"
        nome = f"[{p['titulo']}]({p['link']})" if p.get("link") else p["titulo"]
        forma = {"REELS": "Reels", "FEED": "Carrossel"}.get(p.get("formato"), p.get("formato") or "")
        if p.get("teste"):
            forma += " (teste)"
        linhas.append(f"| {nome} | {forma} | {fmt(p.get('views'))} | {fmt(p.get('reach'))} | {fmt(p.get('curtidas'))} | "
                      f"{fmt(p.get('comentarios'))} | {fmt(p.get('shares'))} | {fmt(p.get('saved'))} | {tempo} |")
    (AQUI / "METRICAS.md").write_text("\n".join(linhas) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
