from dataclasses import dataclass
import numpy as np
import math
from enum import Enum, auto
import ucenie

SMERY = [(0,1), (1,0), (0,-1), (-1,0)]

#Určuje všetko, čo má každý agent spoločné
class Agenti:
    AKCIE = []
    vzdialenost_ignorovania_kriz = 1.5
    tolerancia = 0.05
    oznacenia_veci = np.zeros(12, dtype=int)
    oznacenia_veci[[0,1,5,11]]= [0,1,2,3]

    class Pohyb(Enum):#Zoznám pohybov a ich "kódov"
            DOPREDU = auto()
            VLAVO = auto()
            VPRAVO = auto()
            OTOCENIE180= auto()
            ZASTAV = auto()
            SPOMAL = auto()
            ZRYCHLI = auto()
            UTOK = auto()
        
    
    def __init__(self, sur, uhol, vyska, sirka, fov,n_luce):
        self.ppo = None
        self.pozicia = sur
        self.uhol_agent = uhol 
        self.polomer = 0.3
        self.v_zrychlena = 0.2
        self.v_max_zaklad = 0.2
        self.v_max = self.v_max_zaklad
        self.w_max = math.radians(11)
        self.cielovy_uhol = None
        self.miesto_konca = None
        self.dlzka_bufferu = 3
        self.alfa = (np.arange(n_luce)+0.5) * (fov/n_luce) - fov/2
        self.zahliadnut_protivnika = None
        self.d_minimalna = np.inf
        self.vidim_protivnika = False
        self.mierka_pohybu = (self.dlzka_bufferu-1)*self.v_max_zaklad
        self.OKNO = 2
        self.uci_sa = True
        self.pocty_akcii = np.zeros(len(self.AKCIE), dtype=int)
        self.reset_pamate(vyska,sirka)
        
    def pripoj_ppo(self, vektor_dimenzie, **kw):
        self.ppo = ucenie.PPOAgent(vektor_dimenzie,len(self.AKCIE), skryte=[128,64],**kw)
        self.uci_sa = True 

    def reset_pamate(self,vyska,sirka):
        self.kratkodoba_pamat = np.tile(np.array(self.pozicia, dtype=float), (self.dlzka_bufferu,1))    
        self.i = 0
        self.dlhodoba_pamat = np.zeros((vyska,sirka))
        self.a, self.predch_akcia = 0, None
        self.suma_r = 0.0
        self.vek_informacie = 1000
        self.vidim_protivnika, self.d_minimalna = False, np.inf

    
    
    
    
    
    def zapis_kratko(self):
        y_agent,x_agent = self.pozicia
        self.kratkodoba_pamat[self.i] = (y_agent,x_agent)
        self.i=(self.i + 1)%3

    def zapis_dlho(self):
        y_agent, x_agent = self.pozicia
        bunka_y,bunka_x = int(y_agent),int(x_agent)
        self.dlhodoba_pamat[bunka_y,bunka_x] +=1

    def protivnik_zhliadnut(self,vysledok_pozorovania):
            pozorovanie = np.asarray(vysledok_pozorovania)
            kod,vzdialenost = pozorovanie[:,0], pozorovanie[:,1]
            luce_zasiahnutia = np.where(kod == self.KOD_PROTIVNIK)[0]
            
            self.vidim_protivnika = luce_zasiahnutia.size > 0
    
            if self.vidim_protivnika:
                k = luce_zasiahnutia[np.argmin(vzdialenost[luce_zasiahnutia])]
                uhol = self.uhol_agent + self.alfa[k]
                y_agenta,x_agenta = self.pozicia
                stopa_x,stopa_y = x_agenta + vzdialenost[k] * np.cos(uhol), y_agenta + vzdialenost[k] * np.sin(uhol)
                  
                self.zahliadnut_protivnika = (stopa_y,stopa_x)
                self.vek_informacie = 0
                self.d_minimalna = float(vzdialenost[k])
            
            else: 
                self.vek_informacie = min(self.vek_informacie + 1, 1000)
                self.d_minimalna = np.inf

    def vektor_neuronovej(self,vysledok_pozorovania):
                    
                    cos_agent,sin_agent = math.cos(self.uhol_agent), math.sin(self.uhol_agent)
                    H,W = self.dlhodoba_pamat.shape
            
                    #Normalizovane vysledky z funkcie range agentov, pričom len(self.oznacenia_veci) je len použite pre všeobecosť v pripade doplnenia kategorií, čo bude funkcia vracať 
                    pozorovanie = np.asarray(vysledok_pozorovania, dtype=float)
                    kod = self.oznacenia_veci[pozorovanie[:,0].astype(int)]
                    d_poz = np.clip(pozorovanie[:,1]/self.range,0.0,1.0)
                    norma_kod_d_poz = np.concatenate((np.eye(4)[kod],d_poz[:,None]),axis=1).ravel()
                    #Normalizacia protivnika resp. zahliadnutia protivnika aj s jeho stopu, vekom a či ho vidí. Relativné suradnice sú použite, pri navigaci ak chceeme lepšiu generalizaciu
                    #Kedze agent len vie, kde sa protivnik nachadza od neho. Kratkodoba bude tiež využivať toto. Ak by sme chceli napr., aby sa agent naučil na mape konkretné lokacie kombinacia absolutnej a relativnej je možnosť 
            
                    if self.zahliadnut_protivnika is None:
                        norma_stopa = np.zeros(3)
                    else:
                        dy = self.zahliadnut_protivnika[0] - self.pozicia[0]
                        dx = self.zahliadnut_protivnika[1] - self.pozicia[1]
                        dopredu = dx * cos_agent + dy * sin_agent
                        dostrany = - dx * sin_agent + dy * cos_agent
                        norma_stopa = np.array([np.clip(dopredu/self.range,-1,1),
                                                np.clip(dostrany/self.range,-1,1), 1.0])
                        
                        
                    norma_vek = np.exp(-self.vek_informacie/50.0)
                    
            
            
                    #Kratkodoba pamat cice 
                    buffer = np.roll(self.kratkodoba_pamat, -self.i, axis=0)
                    kratka_pamat = []
                    for y,x in buffer:
                        dopredu,dostrany = (x - self.pozicia[1]) * cos_agent + (y - self.pozicia[0]) * sin_agent,- (x - self.pozicia[1]) * sin_agent + (y - self.pozicia[0]) * cos_agent
                        kratka_pamat +=[np.clip(dopredu/self.mierka_pohybu, -1, 1), np.clip(dostrany/self.mierka_pohybu, -1,1)]
            
                    #Dlhodoba pamat, cicky
                    dlha_pamat = []
                    for i in range(-self.OKNO, self.OKNO + 1):
                        for j in range(-self.OKNO, self.OKNO + 1):
                            wx,wy = self.pozicia[1] + i * cos_agent - j * sin_agent, self.pozicia[0] + i * sin_agent + j * cos_agent
                            by, bx = int(np.floor(wy)), int(np.floor(wx))
                            if (0 <= by < H and 0 <= bx <W):
                                n = self.dlhodoba_pamat[by,bx]
                            else:
                                n = 0.0
                            dlha_pamat.append(n/(n+10))
            
                    rychlost = float(self.v_max > self.v_max_zaklad)
                    uholova_rychlost = self.w_max/0.1
                            
            
            
                    return np.concatenate((norma_kod_d_poz,norma_stopa, [norma_vek,float(self.vidim_protivnika),rychlost],kratka_pamat, dlha_pamat, [len(self.AKCIE)]))       

    def rozhodni(self, vysledok_pozorovania):
        self.vektor_pozorovania = self.vektor_neuronovej(vysledok_pozorovania)
        self.a, self.logp, self.v = self.ppo.act(self.vektor_pozorovania)
        return self.AKCIE[self.a]

    def zapis_prechod(self, r, done):
        self.ppo.store(self.vektor_pozorovania, self.a, self.logp,self.v, r, done)
#Specificky typ agenta - Lovec
class Lovec(Agenti):
    AKCIE = [
        (Agenti.Pohyb.DOPREDU),
        (Agenti.Pohyb.VLAVO),
        (Agenti.Pohyb.VPRAVO),
        (Agenti.Pohyb.OTOCENIE180),
        (Agenti.Pohyb.ZASTAV),
        (Agenti.Pohyb.SPOMAL),
        (Agenti.Pohyb.UTOK),
        ]
    KOD_PROTIVNIK = 11
    range = 8
    trieda =5
    zivot = True
    zastavujuca_vzdialenost = 0.4
    vzdialenost_pokracuj = 1.7
    prah_bok = 0.7
    vidim_protivnika = False
    v_max = 0.1
    v_max_zaklad = 0.1
    
    
#Specificky typ agenta - Korist      
class Korist(Agenti):
    AKCIE = [
            (Agenti.Pohyb.DOPREDU),
            (Agenti.Pohyb.VLAVO),
            (Agenti.Pohyb.VPRAVO),
            (Agenti.Pohyb.OTOCENIE180),
            (Agenti.Pohyb.ZASTAV),
            (Agenti.Pohyb.SPOMAL),
            (Agenti.Pohyb.ZRYCHLI),
            ]
    KOD_PROTIVNIK = 5
    range = 18
    trieda = 11
    zivot = True
    zastavujuca_vzdialenost = 0.4
    vzdialenost_pokracuj = 1.7
    prah_bok = 0.7
    v_max=0.1
    v_max_zaklad = 0.1
    v_zrychlena = 0.2
    n_akcii = 2

    def aktualizuj_v(self,zrychli):
        if zrychli:
            self.v_max = self.v_zrychlena
        else:
            self.v_max = self.v_max_zaklad
    
                
   
    
    
                
       