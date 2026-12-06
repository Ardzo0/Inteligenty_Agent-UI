import json
import os

import matplotlib.pyplot as plt
import numpy as np

from matplotlib.colors import to_rgba
from matplotlib.lines import Line2D
import ucenie 

from simulacne_prostredie import Parametre, Prostredie, Odozva, Rezim

import matplotlib as pltm

np.set_printoptions(threshold=np.inf)
np.set_printoptions(linewidth=300)


GRADIENT_CHECK = True
TRENING = True
KROKOV_NA_SNIMOK = 1
ULOZ_KAZDYCH = 500
MAX_EPIZOD = 100_000


HERE = os.path.dirname(os.path.abspath(__file__))
ULOZ_DIR = os.path.join(HERE, "Ulozene")
META = os.path.join(ULOZ_DIR, "meta.json")
os.makedirs(ULOZ_DIR, exist_ok=True)

FARBA_TYPU = {"Lovec": "tab:red", "Korist": "tab:blue"}
FARBA_REZIMU = {Rezim.STOJ: "gray", Rezim.DOPREDU: "limegreen", Rezim.OTOCENIE: "orange"}
UTOKY = (Odozva.UTOK_POKUS, Odozva.UTOK_OK, Odozva.UTOK_MIMO)
PROBLEMY = (Odozva.NELEGALNE, Odozva.NARAZ)

stav = {"trening": TRENING, "pauza": False, "kroky": KROKOV_NA_SNIMOK, "uloz":False}

def cesta_siete(i,agent):
     return os.path.join(ULOZ_DIR, f"{i}_{type(agent).__name__.lower()}.npz")

def uloz_vsetko(pr):
    for i, agent in enumerate(pr.agents):
        if agent.ppo is not None:
           agent.ppo.save(cesta_siete(i,agent))
    with open(META, "w") as f:
         json.dump({"epizoda": pr.epizoda},f)
    print(f"uložené (epizóda {pr.epizoda})")

def nacitaj_vestko(pr):
    for i,agent in enumerate(pr.agents):
        c = cesta_siete(i,agent)
        if not os.path.exists(c):
            continue
        try:
            agent.ppo.load(c)
            print("načítané:", c)
        except (ValueError, OSError, KeyError) as e:
            os.replace(c, c + ".stary")
            print(f"{c}: {e} -> premenované .stary, tento agent začína odznova")
    
    if os.path.exists(META):
        with open(META) as f:
            pr.epizoda = json.load(f).get("epizoda", 0)


def over_gradeinty(pr):
    videne = {}
    for agent in pr.agents:
        videne.setdefault(type(agent).__name__, agent)
    for nazov, agent in videne.items():
        n_vstupov = agent.ppo.actor.n_vstupov
        print(f"gradient_check {nazov}: vstup {n_vstupov}, akcií { len(agent.AKCIE)}")
        if not ucenie.gradient_check(obs_dim = n_vstupov, n_actions = len(agent.AKCIE)):
            raise SystemExit("gradient_check zlyhal, orpav MLP alebo ppo_straty_a_grad")

def prepni_rezim(pr, trening):
    for agent in pr.agents:
        agent.uci_sa = trening
        agent.ppo.rollout.clear()
        pr.makro[agent].ma_prechod = False

def na_klaves(e):
    if e.key == "t":
        stav["trening"] = not stav["trening"]
        prepni_rezim(prostredie, stav["trening"])
    elif e.key == "u":
        stav["uloz"] = True
    elif e.key == "x":
        stav["pauza"] = not stav["pauza"]
    elif e.key in ("+","="):
        stav["kroky"] = min(stav["kroky"] * 2,1024)
    elif e.key in ("-", "_"):
        stav["kroky"] = max(stav["kroky"] //2,1)

def stopa_pozicia(agent):
    s = agent.zahliadnut_protivnika
    if s is None:
        return None
    s = np.asarray(s, dtype=float).ravel()
    if s.size != 2 or s[0] < 0:
        return None
    return float(s[0], float(s[1]))

class Pohlad:
    def __init__(self,pr):
        self.pr = pr
        n = len(pr.agents)
        self.farby = [FARBA_TYPU.get(type(a).__name__, "tab:green") for a in pr.agents]  
        self.fig, self.ax = plt.subplots(figsize=(10,7))
        self.fig.subplots_adjust(right=0.70)
        self.obraz = self.ax.imshow(pr.rozlozenie_prostredia, cmap="gray_r", vmin=0, vmax=1)
        H, W = pr.rozlozenie_prostredia.shape
        self.ax.set_xlim(-0.5,W-0.5)
        self.ax.set_ylim(H - 0.5, -0.5)
        self.ax.set_autoscale_on(False)

        nuly = np.zeros((n,2))
        self.telo = self.ax.scatter(nuly[:,0], nuly[:,1], s=150, c=self.farby, edgecolors="black", zorder=3)
        self.bodka = self.ax.scatter(nuly[:,0], nuly[:,1], s=45, c="gray", edgecolors="black", zorder=5)
        self.ciel = self.ax.scatter(nuly[:,0], nuly[:,1], s =80, marker="x", c=self.farby, zorder=2)
        self.stopa = self.ax.scatter(nuly[:,0], nuly[:,1], s=90, marker="D", facecolors="none",
                                     edgecolors=self.farby, zorder=2)
        
        kw = dict(angles="xy", scale_units="xy", scale=1)
        self.pohlad = self.ax.quiver(nuly[:,0], nuly[:,1], np.ones(n), np.zeros(n),
                                     width=0.008, color="black", zorder=4, **kw)
        self.cuhol = self.ax.quiver(nuly[:,0], nuly[:,1], np.ones(n), np.zeros(n),
                                    width=0.005, color="orange", zorder=4,**kw)
        self.cary = [self.ax.plot([],[], "-", lw=1, color=f,alpha=0.7, zorder=1)[0] for f in self.farby]
        self.popisy = [self.ax.text(0,0, "", fontsize=7, ha="center", va="bottom", zorder=6,
                                    bbox=dict(facecolor="white",alpha=0.8,pad=1,lw=0)) for _ in range(n)]
        
        self.legenda()


    def legenda(self):
        def bod(farba,popis):
            return Line2D([0],[0], marker="o", color="w", markerfacecolor=farba,
                          markeredgecolor="black", markersize=7, label=popis)
        h = [bod("limegreen", "ide dopredu"), bod("orange","otáča sa"),
             bod("gray", "stojí/čaká"), bod("red", "útok"), bod("magenta","nelegálne / náraz"),
             Line2D([0],[0], color="black", lw=2, label="šípka: smer pohľadu"),
             Line2D([0],[0], color="orange", lw=2, label="šípka: cieľový uhol"),
             Line2D([0],[0], marker="x",color="gray", lw=0, label="x: cieľové miesto"),
             Line2D([0],[0], marker="D",color="gray", markerfacecolor="none",lw=0, 
                    label="kosoštvorec: posledná stopa"),
             Line2D([0],[0], color="gray", lw=1, label="čiara: protivníka teraz vidí")]
        self.ax.legend(handles=h, loc="upper left", bbox_to_anchor=(1.02,1.0), fontsize=7, frameon=False)

    def aktualizuj(self, koniec_text):
        pr = self.pr
        n = len(pr.agents)
        poz = np.full((n,2), np.nan)
        smer = np.full((n,2), np.nan)
        cuhol = np.full((n,2), np.nan)
        ciel = np.full((n,2), np.nan)
        stopa = np.full((n,2), np.nan)
        farby_bodky, hrany_stopy = [], []

        for i,agent in enumerate(pr.agents):
            if not agent.zivot:
                farby_bodky.append("gray")
                hrany_stopy.append(to_rgba("black",0.0))
                self.popisy[i].set_text("")
                self.cary[i].set_data([],[])
                continue

            y,x = agent.pozicia
            px,py = x -0.5, y - 0.5
            m = pr.makro[agent]
            rezim = pr.rezim(m)
            odoz = getattr(agent,"posledna_odozva", None)
            akcia = agent.AKCIE[agent.a].name

            poz[i] = (px,py)
            smer[i] = (1.2 * np.cos(agent.uhol_agent), 1.2 * np.sin(agent.uhol_agent))
            if m.cielovy_uhol is not None:
                cuhol[i] = (1.7 * np.cos(m.cielovy_uhol), 1.7 * np.sin(m.cielovy_uhol))
            if m.miesto_konca is not None:
                ciel[i] = (m.miesto_konca[1] - 0.5, m.miesto_konca[0]-0.5)

            s = stopa_pozicia(agent)
            if s is not None:
                stopa[i] = (s[1] - 0.5, s[0]-0.5)
                hrany_stopy.append(to_rgba(self.farby[i], float(np.exp(-agent.vek_informacie/50.0))))
                if agent.vidim_protovnika:
                    self.cary[i].set_data([px,s[1]-0.5], [py, s[0]-0.5])
                else:
                    self.cary[i].set_data([],[])
            else:
                hrany_stopy.append(to_rgba(self.farby[i], 0.0))
                self.cary[i].set_data([],[])

            if odoz in PROBLEMY:
                farby_bodky.append("magenta")
            elif odoz in UTOKY:
                farby_bodky.append("red")
            else:
                farby_bodky.append(FARBA_REZIMU[rezim])

            text = f"{akcia}\n{rezim.name}"
            if odoz in PROBLEMY or odoz in UTOKY:
                text += f" {odoz.name}"
                self.popisy[i].set_position((px,py -0.7))
                self.popisy[i].set_text(text)

        self.telo.set_offsets(poz)
        self.bodka.set_offsets(poz + np.array([0.45, -0.45]))
        self.bodka.set_facecolors(farby_bodky)
        self.ciel.set_offsets(ciel)
        self.stopa.set_offsets(stopa)
        self.stopa.set_edgecolors(hrany_stopy)
        self.pohlad.set_offsets(poz)
        self.pohlad.set_UVC(smer[:,0], smer[:,1])
        self.cuhol.set_offsets(poz)
        self.cuhol.set_UVC(cuhol[:,0], cuhol[:,1])
        self.obraz.set_data(pr.rozlozenie_prostredia)

        stat = getattr(pr, "stat", None)
        uspech = f"cyhtenie(100): {np.mean(stat.podiel[-100:]):.2f}" if stat and stat.podiel else ""
        self.ax.set_title(f"ep: {pr.epizoda} tik: {pr.tick}"
                          f"{' TRÉNING' if stav['trening'] else ' SLEDOVANIE'} x{stav['kroky']}"
                          f"{'   PAUZA' if stav['pauza'] else ''}{uspech} {koniec_text}", fontsize=9)

    
parametre = Parametre(sirka =25, vyska=25, n_lovec=1, n_obet=1, seed=None,fov=180,n_luce=180)
prostredie = Prostredie(parametre)
prostredie.pripoj_siete(n_steps=2048)
nacitaj_vestko(prostredie)
if GRADIENT_CHECK:
    over_gradeinty(prostredie)
prostredie.reset()
prepni_rezim(prostredie,stav["trening"])

plt.ion()
pohlad = Pohlad(prostredie)
pohlad.fig.canvas.mpl_connect("key_press_event", na_klaves)

posledne_ulozenie = prostredie.epizoda // ULOZ_KAZDYCH
posledna_ep, zobraz_koniec = prostredie.epizoda, 0

try:
    while plt.fignum_exists(pohlad.fig.number) and prostredie.epizoda < MAX_EPIZOD:
        if not stav["pauza"]:
            for _ in range(stav["kroky"]):
                prostredie.krok()
        if prostredie.epizoda != posledna_ep:
            posledna_ep, zobraz_koniec = prostredie.epizoda, 40
            zobraz_koniec = max(0, zobraz_koniec - 1)
            pohlad.aktualizuj(prostredie.posledny_koniec if zobraz_koniec else "")
            plt.pause(0.03 if stav["kroky"] == 1 else 0.001)

        if stav["uloz"] or prostredie.epizoda // ULOZ_KAZDYCH > posledne_ulozenie:
            posledne_ulozenie = prostredie.epizoda // ULOZ_KAZDYCH
            stav["uloz"] = False
            uloz_vsetko(prostredie)

finally:
    uloz_vsetko(prostredie)            

    



          
    
    
    