from dataclasses import dataclass
import numpy as np
import math
from mazelib import Maze
from mazelib.generate.Ellers import Ellers
import random
from enum import Enum, auto
import agenti 

P = agenti.Agenti.Pohyb
SMERY = [(0,1),(1,0),(0,-1),(-1,0)]

DOSAH_UTOKU = 0.4
MAX_TIKOV = 1000
MAX_TIKOV_AKCIE = 60
EPS_UHOL = 0.02
MIN_VZ_STARTU = 5.0

R_KROK_LOVEC, R_CHYTENIE, R_UTOK_MIMO = -0.001,1.0,-0.02
R_KROK_KORIST, R_CHYTENA = 0.001, -1.0

#TODO Treba pozrieť bugy v pohybe, kedze to nefunguje a každa akcia nebola ani raz spravena
class Odozva(Enum):
    OK = auto()
    NELEGALNE = auto()
    NARAZ = auto()
    UTOK_POKUS = auto()
    UTOK_OK = auto()
    UTOK_MIMO = auto()

PENALIZACIA = {Odozva.NELEGALNE: -0.05, Odozva.NARAZ: -0.01}

class Rezim(Enum):
    STOJ = auto()
    DOPREDU = auto()
    OTOCENIE = auto()

@dataclass
class Makro:
    cielovy_uhol: float | None = None
    miesto_konca: tuple | None = None
    faktor_v: float = 1.0
    tiky: int = 0
    r_acc: float = 0.0
    ma_prechod: bool = False

@dataclass
#Trieda pre uchovavanie vstupov potrebnych pre prostredie
class Parametre:
    sirka:int 
    vyska: int 
    n_lovec: int 
    n_obet: int 
    seed: int 
    fov: int
    n_luce: int
    pevne_bludisko: bool = False

class Statistika:
    def __init__(self, okno=100):
        self.okno = okno
        self.podiel, self.dlzka, self.r_lovec, self.r_korist = [],[],[],[]
    def pridaj(self, podiel, dlzka, r_lovec, r_korist):
        self.podiel.append(podiel); self.dlzka.append(dlzka)
        self.r_lovec.append(r_lovec); self.r_korist.append(r_korist)    
    def vypis(self, epizoda):
        o = self.okno
        print(f"ep {epizoda}: chytenia {np.mean(self.podiel[-o:]):.2f} dlzka {np.mean(self.dlzka[-o:]):.0f}"
              f"r_lovec {np.mean(self.r_lovec[-o:]):.3f} r_korist {np.mean(self.r_korist[-o:]):.3f}")        
#Trieda pre samotne prostredie na vykonavanie simulacie
class Prostredie:
    def __init__(self, parametre: Parametre):
        self.parametre = parametre
        self.rng = np.random.default_rng(parametre.seed)
        self.tick = 0
        self.agents =[]
        self.pocet_lovec = self.parametre.n_lovec 
        self.pocet_obet = self.parametre.n_obet
        self.pocet_lucov = self.parametre.n_luce
        self.FOV = self.parametre.fov
        self.stat = Statistika()
        self.epizoda = 0
        self.rozlozenie_prostredia = self.generacia_prostredia() 
        self.vyska, self.sirka = self.rozlozenie_prostredia.shape
        self.posledny_koniec = ""
        self.vytvor_agentov()
        self.reset()
    
    def generacia_prostredia(self):
        
        gen = Maze()
        np.random.seed()
        gen.generator = Ellers(self.parametre.sirka, self.parametre.vyska)
        gen.generate()

        
        return np.array(gen.grid,dtype=int)

    def vytvor_agentov(self):
        fov = math.radians(self.FOV)
        self.agents = []
        for i in range(self.pocet_lovec + self.pocet_obet):
            trieda = agenti.Lovec if i < self.pocet_lovec else agenti.Korist
            self.agents.append(trieda((0.5,0.5), uhol=0.0, vyska=self.vyska, sirka=self.sirka,
                                      fov = fov, n_luce=self.pocet_lucov))
        self.lovci = [a for a in self.agents if isinstance(a,agenti.Lovec)]    
        self.obete = [a for a in self.agents if isinstance(a,agenti.Korist)]
        self.makro = {agenti: Makro() for agenti in self.agents} 

    def vyber_pozicie(self, volne):
        for _ in range(100):
            poz = volne[self.rng.choice(len(volne), len(self.agents), replace=False)]
            if all(np.hypot(*(poz[i] - poz[j])) >= MIN_VZ_STARTU
                for i in range(len(poz)) for j in range( i +1, len(poz))):
                    break
        return poz        
    def reset(self):
        self.generator_nahodnych_cisiel = np.random.default_rng(self.parametre.seed)
       
        self.posledna_odozva = None
        #Vytvaranie Prostredia s grid tematikou 
        #Podľa celkového počtu agentov vyberie tabulku nulových polií pomoocu argwhere teraz tam je 2, pretoze testujem custom spawn v strede
        #math.pi/2#Štartovací uhol pre agenta v tomto pripade sa každý agent pozerá dole. Všetky uhly sú v radianoch, lebo math.sin, math.cos pracuju s nimi. V buducnosti je možne...
        #Spraviť nahodné uhly nech im to da od 0 - math.pi * 2
        if not self.parametre.pevne_bludisko:
            self.rozlozenie_prostredia = self.generacia_prostredia()
        self.tick = 0
        volne = np.argwhere(self.rozlozenie_prostredia == 0) +0.5
        for agent, poz in zip(self.agents, self.vyber_pozicie(volne)):
            agent.pozicia = (float(poz[0]), float(poz[1]))
            agent.uhol_agent = float(self.rng.integers(0,4)) * math.pi/2
            agent.zivot = True
            agent.reset_pamate(self.vyska, self.sirka)
            self.makro[agent] = Makro()


    def pripoj_siete(self,**kw):
        for agent in self.agents:
            pozorovanie = self.range_agentov(agent)
            dim = len(agent.vektor_neuronovej(pozorovanie))
            agent.pripoj_ppo(dim,**kw)
    def range_agentov(self,agent):
        visible=[]
        pozorovatelia = []

        pocet_rays = self.pocet_lucov
        y_agent,x_agent = agent.pozicia
        vy,vx,hy,hx = y_agent, x_agent,y_agent,x_agent 
        uhol = agent.uhol_agent   
        dof,uhol_luca,bunka_x, bunka_y=0,0,0,0
        ray_x,ray_y,y_offset,x_offset=0,0,0,0
        final_distance,pomocne_oznacenie_h,pomocne_oznacenie_v,oznacenie=0,0,0,0
        distH,distV = 1000000,1000000
         
        for agentos in self.agents:
            if agentos is agent or not agentos.zivot:
                continue
            else:    
                dy = agentos.pozicia[0] - y_agent
                dx = agentos.pozicia[1] - x_agent
                w2= dy**2 + dx**2
            
            pozorovatelia.append((agentos,dy,dx,w2))
       
        fov = math.radians(self.FOV)
        for i in range(pocet_rays):
            dof=0
            distH,distV=1000000,1000000
            pomocne_oznacenie_h,pomocne_oznacenie_v=0,0
            final_distance,oznacenie = 0,0
            
            if pocet_rays == 1:
                    offset = 0
            else:
                offset = -fov / 2 + i * fov / (pocet_rays - 1)
                
            uhol_luca = uhol + agent.alfa[i]
            ux,uy = math.cos(uhol_luca), math.sin(uhol_luca)
            delta_y,delta_x = uy * 5, ux * 5  

             
            #Horizontalne luce  
            if delta_y < 0: #Pozeranie hore
                ray_y = math.floor(y_agent) - 0.001
                ray_x = (y_agent - ray_y )*(-delta_x/delta_y)+x_agent
                y_offset = -1
                x_offset =-y_offset*(-delta_x/delta_y)
                
            if delta_y > 0: #Pozeranie dole
                ray_y = math.floor(y_agent) + 1
                ray_x = (y_agent - ray_y )*(-delta_x/delta_y)+x_agent
                y_offset = 1
                x_offset =-y_offset*(-delta_x/delta_y)
                
            if delta_y == 0: #Pozeranie v pravo a lavo
                ray_x=x_agent
                ray_y=y_agent
                dof=8
            while dof < 8:
                bunka_x = math.floor(ray_x)
                bunka_y = math.floor(ray_y)
                
                if 0 <= bunka_y < self.vyska and 0 <= bunka_x < self.sirka and self.rozlozenie_prostredia[bunka_y][bunka_x] == 1: #trafili sme stenu
                    hx = ray_x
                    hy= ray_y
                    distH = math.sqrt((hx-x_agent)*(hx-x_agent)+(hy-y_agent)*(hy-y_agent))
                    pomocne_oznacenie_h = 1
                    dof = 8
                else: #dalsia ciara
                    ray_x += x_offset
                    ray_y += y_offset
                    dof += 1
            dof=0
                #Vertikalne luce
            if delta_x < 0: #Pozeranie vlavo
                ray_x = math.floor(x_agent) - 0.001
                ray_y = (x_agent - ray_x )*(-delta_y/delta_x)+y_agent
                x_offset = -1
                y_offset =-x_offset*(-delta_y/delta_x)
                                        
            if delta_x > 0: #Pozeranie vpravo
                ray_x = math.floor(x_agent) + 1
                ray_y = (x_agent - ray_x )*(-delta_y/delta_x)+y_agent
                x_offset = 1
                y_offset =-x_offset*(-delta_y/delta_x)
                                        
            if delta_x == 0: #Pozeranie hore, dole
                ray_x=x_agent
                ray_y=y_agent
                dof=8
            while dof < 8:
                bunka_x = math.floor(ray_x)
                bunka_y = math.floor(ray_y)
                if 0 <= bunka_y < self.vyska and 0 <= bunka_x < self.sirka and self.rozlozenie_prostredia[bunka_y][bunka_x] == 1: #trafili sme stenu
                    dof = 8
                    vx= ray_x
                    vy= ray_y
                    distV = math.sqrt((vx-x_agent)*(vx-x_agent)+(vy-y_agent)*(vy-y_agent))
                    pomocne_oznacenie_v=1
                else: #dalsia ciara
                    ray_x += x_offset
                    ray_y += y_offset
                    dof +=1
                  
            if distV < distH:
                    ray_x=vx
                    ray_y=vy
                    final_distance = distV
                    oznacenie = pomocne_oznacenie_v
            else:# distH <distV
                    ray_x=hx
                    ray_y=hy    
                    final_distance = distH
                    
                    oznacenie = pomocne_oznacenie_h

            for agentos, dy, dx, w2 in pozorovatelia:
                tc = dy * uy + dx * ux 
                if tc <=0:
                    continue
                h2 = w2 - tc**2
                r2=agentos.polomer**2
                if h2 > r2:
                    continue
                t = tc - math.sqrt(r2-h2)
                if t < final_distance:
                    final_distance = t
                    oznacenie = agentos.trieda

            final_distance = max(0.0, final_distance - agent.polomer)
            if final_distance > agent.range:
                    oznacenie =0
                    final_distance = agent.range


            visible.append((oznacenie,final_distance))           
            #https://www.youtube.com/watch?v=gYRrGTC7GtA&t=376s tutorial, pri nechapani bola vyuzita AI

        return visible
    def je_volna(self,bunka):
        by,bx = math.floor(bunka[0]), math.floor(bunka[1])
        return (0 <= by < self.vyska and 0 <= bx < self.sirka
                and self.rozlozenie_prostredia[by][bx] != 1)
    def chyba_uhla(self, agent,m):
        return(m.cielovy_uhol - agent.uhol_agent + math.pi) % (2 * math.pi) - math.pi

    def cielovy_uhol(self,agent, posun):
        k = round(agent.uhol_agent / (math.pi/2))
        return ((k + posun)%4)* math.pi/2

    def cielova_bunka(self,agent):
        k = round(agent.uhol_agent/ (math.pi/2)) % 4
        dy,dx = SMERY[k]
        return (math.floor(agent.pozicia[0])+ dy + 0.5, math.floor(agent.pozicia[1])+ dx + 0.5)

    def dosiahol_miesto(self, agent,m):
        k = round(agent.uhol_agent/ (math.pi/2)) % 4
        dy,dx = SMERY[k]

        return (m.miesto_konca[0] - agent.pozicia[0]) * dy + (m.miesto_konca[1] - agent.pozicia[1]) * dx <=0.0
    
    def volny(self,m):
        return m.cielovy_uhol is None and m.miesto_konca is None

    def rezim(self, m):
        if m.cielovy_uhol is not None:
            return Rezim.OTOCENIE
        if m.miesto_konca is not None:
            return Rezim.DOPREDU
        return Rezim.STOJ
    
    def posun_makra(self,agent,m):
        if m.cielovy_uhol is not None and abs(self.chyba_uhla(agent,m)) < EPS_UHOL:
            m.cielovy_uhol = None
        if m.miesto_konca is not None and self.dosiahol_miesto(agent,m):
            m.miesto_konca = None
        if not self.volny(m):
            m.tiky += 1
            if m.tiky > MAX_TIKOV_AKCIE:
                m.cielovy_uhol = m.miesto_konca = None

    def zacni(self, agent, m, akcia):
        m.cielovy_uhol = m.miesto_konca = None
        m.tiky = 0
        m.faktor_v = {P.SPOMAL: 0.5, P.ZRYCHLI: 2.0}.get(akcia, 1.0)

        if akcia in (P.DOPREDU, P.SPOMAL, P.ZRYCHLI):
            cielova = self.cielova_bunka(agent)
            if not self.je_volna(cielova):
                return Odozva.NELEGALNE
            m.miesto_konca = cielova
        elif akcia is P.VLAVO:
            m.cielovy_uhol = self.cielovy_uhol(agent, -1)
        elif akcia is P.VPRAVO:
            m.cielovy_uhol = self.cielovy_uhol(agent,+1)
        elif akcia is P.OTOCENIE180:
            m.cielovy_uhol = self.cielovy_uhol(agent,2)
        elif akcia is P.UTOK:
            return Odozva.UTOK_POKUS if isinstance(agent, agenti.Lovec) else Odozva.NELEGALNE                               
        return Odozva.OK
    
    

        
    
    def rychlosti(self,agent, m):
        rezim = self.rezim(m)
        if rezim == Rezim.DOPREDU:
             return agent.v_max * m.faktor_v, 0.0
        if rezim == Rezim.OTOCENIE:
             return 0.0, max(-agent.w_max, min(agent.w_max, self.chyba_uhla(agent,m)))
        return 0.0,0.0
        
    
    def integruj(self, agent, v,w):
         y_agent, x_agent = agent.pozicia
         uhol = agent.uhol_agent
         stred = uhol + w /2
         y_agent += v * math.sin(stred)  
         x_agent += v * math.cos(stred)
         agent.uhol_agent = (uhol +w) % (2 * math.pi)
         return y_agent,x_agent
    
    def vytlac_zo_steny(self, y_agent, x_agent, r):
         vyska, sirka = self.vyska, self.sirka
         for _ in range(2):
              by, bx = math.floor(y_agent), math.floor(x_agent)
              for cy in range(by -1, by + 2):
                   for cx in range(bx -1, bx+2):
                        if not (0 <= cy < vyska and 0 <= cx < sirka):
                            continue
                        if self.rozlozenie_prostredia[cy][cx] !=1:
                             continue
                        ny = min(max(y_agent,cy), cy + 1)
                        nx = min(max(x_agent,cx),cx+1)
                        dy,dx = y_agent -ny, x_agent - nx
                        d2 = dy *dy + dx*dx
                        if 1e-12 < d2 < r *r:
                             d =math.sqrt(d2)
                             y_agent += dy / d *(r-d)
                             x_agent += dx/ d * (r-d)
         return y_agent,x_agent   
    
    def pohyb(self,agent,m):
        v,w = self.rychlosti(agent,m)
        y,x = self.integruj(agent,v,w)
        y2,x2 = self.vytlac_zo_steny(y,x,agent.polomer)
        if not self.je_volna((y2,x2)):
            m.cielovy_uhol = m.miesto_konca = None
            return Odozva.NARAZ
        agent.pozicia = (y2,x2)
        return Odozva.NARAZ if math.hypot(y2-y,x2-x) > 1e-6 else Odozva.OK         

    def vyhodnot_utoky(self,odozvy):
        chytene = set()
        for lovec in self.lovci:
            if lovec.zivot and odozvy[lovec] is Odozva.UTOK_POKUS:
                ciel,dmin = None, DOSAH_UTOKU
                for o in self.obete:
                    if o.zivot and o not in chytene:
                        d = math.hypot(lovec.pozicia[0]- o.pozicia[0], lovec.pozicia[1]-o.pozicia[1])
                        if d <= dmin:
                            ciel, dmin = o, d
                if ciel is None:
                    odozvy[lovec] = Odozva.UTOK_MIMO
                else:
                    odozvy[lovec] = Odozva.UTOK_OK
                    chytene.add(ciel)
        return chytene

    def odmena(self,agent,odozva,chyteny):
        r = PENALIZACIA.get(odozva,0.0)
        if isinstance(agent, agenti.Lovec):
            r += R_KROK_LOVEC
            if odozva is Odozva.UTOK_OK:
                r += R_CHYTENIE
            elif odozva is Odozva.UTOK_MIMO:
                r += R_UTOK_MIMO
        else:
            r += R_KROK_KORIST
            if chyteny:
                r += R_CHYTENA
        return r
        
    def vnimaj_vsetkych(self):
        for agent in self.agents:
            if agent.zivot:
                agent.pozorovanie = self.range_agentov(agent)
                agent.protivnik_zhliadnut(agent.pozorovanie)
                agent.zapis_kratko()
                agent.zapis_dlho()

    def rozhodni_volnych(self):
        odozvy = {agent: Odozva.OK for agent in self.agents}
        for agent in self.agents:
            if not agent.zivot:
                continue
            m = self.makro[agent]
            self.posun_makra(agent,m)
            if self.volny(m):
                if m.ma_prechod:
                    agent.zapis_prechod(m.r_acc, False)
                akcia = agent.rozhodni(agent.pozorovanie)
                agent.pocty_akcii[agent.a] +=1
                odozvy[agent] = self.zacni(agent,m,akcia)
                m.r_acc, m.ma_prechod = 0.0, agent.uci_sa
        return odozvy
                    
       
    def krok(self):
        #Faza 1 - Prejde pole vytvorených agentov a načíta pozorovanie pre nich a ich reakcie.
        zive = [agent for agent in self.agents if agent.zivot]
        self.vnimaj_vsetkych()
        odozvy = self.rozhodni_volnych()

        for agent in zive:
             if odozvy[agent] is Odozva.OK:
                 odozvy[agent] = self.pohyb(agent,self.makro[agent])

        chytene = self.vyhodnot_utoky(odozvy)
        for agent in zive:
            agent.posledna_odozva = odozvy[agent]

        for o in chytene:
             o.zivot = False
        self.tick += 1
        koniec = (not any(o.zivot for o in self.obete)) or self.tick >= MAX_TIKOV

        for agent in zive:
            m = self.makro[agent]
            r = self.odmena(agent, odozvy[agent], agent in chytene)
            agent.suma_r +=r
            m.r_acc += r
            if (koniec or agent in chytene) and m.ma_prechod:
                agent.zapis_prechod(m.r_acc, True)
                m.ma_prechod = False

        if koniec:
            if chytene:
                self.posledny_koniec = "Chytená"
            elif not any(o.zivot for o in self.obete):
                self.posledny_koniec = "ŽIADNA Korisť"
            else:
                self.posledny_koniec = f"LIMIT {MAX_TIKOV}TIKOV"
            podiel = sum(not o.zivot for o in self.obete) / max(1,len(self.obete))   
            self.stat.pridaj(podiel,self.tick,
                              sum(a.suma_r for a in self.lovci), sum(a.suma_r for a in self.obete))  
            self.epizoda += 1
            if self.epizoda % 100 == 0:
                self.stat.vypis(self.epizoda)

            if self.epizoda % 10 == 0:
                for agent in self.agents:   
                    print(type(agent).__name__, dict(zip([a.name for a in agent.AKCIE], agent.pocty_akcii.tolist())))
            for agent in self.agents:
                agent.pocty_akcii[:]= 0

            self.reset() 
             