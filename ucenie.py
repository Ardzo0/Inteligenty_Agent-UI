import numpy as np
import os 

from scipy.special import erf

def relu(x):
    return np.maximum(0,x)
def tanh(x):
    return np.tanh(x)
def sigmoid(x):
    return 1/ (1+np.exp(-x))
def leaky_relu(x, alpha=0.01):
    return np.where(x >0, x, alpha * x)
def gelu(x):
    return 0.5 * x * (1 + erf(x / np.sqrt(2)))

def log_softmax(z):
    z = z - z.max(axis=1, keepdims=True)
    return z - np.log(np.exp(z).sum(axis=1, keepdims=True))

class MLP:
    def __init__(self, velkost_vstupu,vrstvy,velkost_vystupov, aktivacna_funkcia="tanh" ,velkost_vah = 1.0, rng=None):
        self.rng = rng or np.random.default_rng()
        self.n_vstupov = velkost_vstupu
        self.n_vystupov,self.n_vrstiev = velkost_vystupov, len(vrstvy)
        self.vahy, self.zaujatosti = [], []
        self.rozmery = [velkost_vstupu] + vrstvy + [velkost_vystupov]
        self.af = aktivacna_funkcia

        #Inicializacia siete - vytavarnie matic vah a zaujatosti, kontrola poslednej vrstvy 
        for i, (n_in, n_out) in enumerate(zip(self.rozmery[:-1],self.rozmery[1:])):
            mierka = np.sqrt(1.0/ n_in)
            if i == len(self.rozmery) - 2:
                mierka *= velkost_vah
            self.vahy.append(self.rng.standard_normal((n_in,n_out)) * mierka)
            self.zaujatosti.append(np.zeros(n_out))

    def params(self):
        return self.vahy + self.zaujatosti

    def prechod_do_dalsej_vrstvy(self, x):
        self.cache = [x]
        aktivacne_hodnoty = x
        n = len(self.vahy)
        for i in range(n):
            z = aktivacne_hodnoty @ self.vahy[i] + self.zaujatosti[i]
            if i == n -1:
                aktivacne_hodnoty = z
            else:
                match self.af:
                    case "tanh":
                        aktivacne_hodnoty = tanh(z)
                    case "relu":
                        aktivacne_hodnoty = relu(z)  
                    case "sigmoid":
                        aktivacne_hodnoty = sigmoid(z)  
                    case "leaky_relu":
                        aktivacne_hodnoty = leaky_relu(z)
                    case "gelu":
                        aktivacne_hodnoty = gelu(z)   
                    case _:
                        raise ValueError("Neznáma aktivačná funkcia")            
            self.cache.append(aktivacne_hodnoty)  

        return aktivacne_hodnoty  
    
    def spatny_prechod_do_vrstvy(self, dout):
        n = len(self.vahy)
        gVahy, gZaujatosti = [None] * n, [None] * n
        d = dout
        for i in reversed(range(n)):
            predosle_aktivacne_hod = self.cache[i]
            gVahy[i] = predosle_aktivacne_hod.T @ d
            gZaujatosti[i] = d.sum(axis=0)
            if i > 0:
                d = (d @ self.vahy[i].T) * (1.0 - predosle_aktivacne_hod ** 2)
        return gVahy + gZaujatosti    

class Optimalizator_ADAM:
    def __init__(self, params, rychlost_ucenia = 3e-4, beta1 = 0.9, beta2 =0.999, epsilon = 1e-8):
        self.p, self.rychlost_ucenia, self.beta1, self.beta2, self.epsilon = params,rychlost_ucenia,beta1,beta2,epsilon
        self.m = [np.zeros_like(p) for p in params]
        self.v = [np.zeros_like(p) for p in params]
        self.t = 0

    def step(self, grads, max_norm=0.5):
        norm = np.sqrt(sum((g**2).sum() for g in grads))
        if norm > max_norm:
             grads = [g * max_norm/ (norm + 1e-8) for g in grads]   
        self.t += 1
        for p, g, m, v in zip(self.p, grads, self.m, self.v):
            m *= self.beta1; m += (1 - self.beta1) * g
            v *= self.beta2; v += (1 - self.beta2) *  g * g
            m_hat = m/ (1 - self.beta1 ** self.t)
            v_hat = v / (1 - self.beta2 ** self.t)
            p -= self.rychlost_ucenia * m_hat / (np.sqrt(v_hat) + self.epsilon)                      

class Rollout:
    def __init__(self):
        self.clear()

    def clear(self):
        self.pozorvania, self.akcie, self.log_p, self.val, self.odmena, self.done = [], [], [],[],[],[]       

    def pridaj(self, pozorovania, a, logp, v, r, done):
        self.pozorvania.append(self.pozorvania); self.akcie.append(a); self.log_p.append(logp)
        self.val.append(v); self.odmena.append(r); self.done.append(done)         

    def __len__(self):
        return len(self.odmena)     

    def polia(self):
        return (np.array(self.pozorvania), np.array(self.akcie, dtype=int), np.array(self.log_p),
                np.array(self.val), np.array(self.odmena), np.array(self.done))   

#Generalized Advantage estimation
def gae(odmena, val, done, posledna_hodnota, gamma=0.99, lam=0.95):
    T = len(odmena)
    adv = np.zeros(T)
    posledna = 0.0
    for t in reversed(range(T)):
        if t == T - 1:
            dalsie_v = posledna_hodnota
        else: 
            dalsie_v = val[t + 1]
        nonterm = 1.0 - done[t]
        delta = odmena[t] + gamma * dalsie_v * nonterm - val[t] 
        posledna = delta + gamma * lam * nonterm * posledna
        adv[t] = posledna

    return adv, adv + val

def ppo_straty_a_gradienty(actor, critic, vektor_poz, akcie, stare_logp, vyhoda, ret, clip = 0.2, ent_coef = 0.01):
    B = len(vektor_poz)
    idx = np.arange(B)

    z = actor.prechod_do_dalsej_vrstvy(vektor_poz)
    logp_all = log_softmax(z)
    pi = np.exp(logp_all)
    logp = logp_all[idx,akcie]
    pomer = np.exp(logp - stare_logp)
    s1 = pomer * vyhoda
    s2 = np.clip(pomer, 1 - clip, 1 + clip) * vyhoda
    ent = -(pi * logp_all).sum(axis = 1)
    straty_actor = -np.minimum(s1,s2).mean() - ent_coef * ent.mean()

    onehot = np.zeros_like(pi)
    onehot[idx, akcie] = 1.0
    aktivne = (s1 <= s2)
    g_pomer = -vyhoda * aktivne / B
    dz = (g_pomer *pomer)[:, None] * (onehot - pi)
    dz += ent_coef * pi * (logp_all + ent[:, None]) / B
    g_actor = actor.spatny_prechod_do_vrstvy(dz)

    v = critic.prechod_do_dalsej_vrstvy(vektor_poz)[:,0]
    straty_critic = 0.5 * ((v - ret ) ** 2).mean()
    g_critic = critic.spatny_prechod_do_vrstvy(((v - ret)/ B)[:, None])

    return straty_actor, straty_critic, g_actor, g_critic, ent.mean()


class PPOAgent:
    def __init__(self, vektor_poz, n_akcie, skryte, rychlost_ucenia = 3e-4, gamma=0.99, lam=0.95,
                 clip=0.2, ent_coef=0.01, epochs = 4,batch = 64, n_steps = 2048, seed = None):
        
        self.rng = np.random.default_rng(seed)
        self.actor = MLP(vektor_poz,[128,64],n_akcie,aktivacna_funkcia="tanh",velkost_vah=0.01, rng=self.rng)
        self.critic = MLP(vektor_poz,[128,64],1,aktivacna_funkcia="tanh",rng=self.rng)
        self.opt_a = Optimalizator_ADAM(self.actor.params(),rychlost_ucenia)
        self.opt_c = Optimalizator_ADAM(self.critic.params(),rychlost_ucenia)
        self.rollout = Rollout()
        self.gamma, self.lam, self.clip, self.ent_coef = gamma, lam, clip, ent_coef
        self.epochs, self.batch, self.n_steps = epochs, batch, n_steps
        self.n_akcie = n_akcie

    def act(self, vektor_poz):
        o = vektor_poz[None,:]
        logp_all = log_softmax(self.actor.prechod_do_dalsej_vrstvy(o))
        if logp_all.shape[-1] != self.n_akcie:
            raise ValueError(f"actor vracia {logp_all.shape[-1]} výstupov, ale očakáva sa {self.n_akcie}")
        p = np.exp(logp_all)[0]
        a = int(self.rng.choice(len(p), p=p))
        v = float(self.critic.prechod_do_dalsej_vrstvy(o)[0,0])
        return a, float(logp_all[0,a]), v

    def store(self, vektor_poz,a, logp, v ,r ,done):
        self.rollout.pridaj(vektor_poz, a, logp, v, r, done)    

    def ready(self):
        return len(self.rollout) >= self.n_steps

    def update(self, posledne_pozorovanie):
        pozorovanie, self.act, stare_logp, val, odmena, done = self.rollout.polia()
        posledne_v = float(self.critic.prechod_do_dalsej_vrstvy(posledne_pozorovanie[None,:])[0,0]) 
        adv, ret = gae(odmena, val, done, posledne_v, self.gamma, self.lam)
        adv = (adv- adv.mean()) / (adv.std() + 1e-8)
        n, ents = len(pozorovanie, [])   
        for _ in range(self.epochs):
            perm = self.rng.permutation(n)
            for i in range(0, n, self.batch):
                b = perm[i:i + self.batch]
                _, _, ga, gc, ent = ppo_straty_a_gradienty(
                    self.actor, self.critic, pozorovanie[b], self.act[b], stare_logp[b], adv[b],
                    ret[b], self.clip, self.ent_coef
                )
                self.opt_a.step(ga)
                self.opt_c.step(gc)
                ents.append(ent)
        self.rollout.clear()
        return {"entropia": float(np.mean(ents)), "priemer_odmeny": float(odmena.mean())}

    def save(self, cesta):
        d = {f"a{i}": p for i,p in enumerate(self.actor.params())}
        d.update({f"c{i}": p for i, p in enumerate(self.critic.params())})
        tmp = cesta + ".tmp.npz"
        np.savez(tmp, **d)
        os.replace(tmp, cesta)

    def load(self, cesta):
        d = np.load(cesta)
        pary = [(f"{pref}{i}",p) for pref, net in (("a", self.actor), ("c", self.critic))
            for i, p in enumerate(net.params())]
        for key, p in pary:
            if key not in d.files or d[key].shape != p.shape:
                raise ValueError("Uložené váhy majú inú achritekrtúru")
        for key, p in pary:
            p[...] = d[key]

def gradient_check(obs_dim=4, n_actions=3, skryte=(8,), davka=16, seed=0, tol=1e-4):
    rng = np.random.default_rng(0)
    actor, critic = MLP(obs_dim,list(skryte),n_actions,aktivacna_funkcia="tanh",rng=rng),MLP(obs_dim,list(skryte),1,aktivacna_funkcia="tanh",rng=rng)
    pozorovanie = rng.standard_normal((davka,obs_dim))
    act = rng.integers(0,n_actions,davka)
    adv, ret = rng.standard_normal(davka), rng.standard_normal(davka)
    logp0 = log_softmax(actor.prechod_do_dalsej_vrstvy(pozorovanie))[np.arange(davka),act]
    stare_logp = logp0 + 0.05 * rng.standard_normal(davka)

    def f():
        return ppo_straty_a_gradienty(actor,critic, pozorovanie, act, stare_logp, adv, ret)
    _,_, ga, gc, _ = f()
    najhorsie = 0.0
    for net, grads, k in ((actor, ga, 0), (critic, gc, 1)):
        for p, g  in zip(net.params(), grads):
            for _ in range(3):
                i = tuple(int(rng.integers(0,s)) for s in p.shape)
                h = 1e-5
                p[i] += h; lp = f()[k]
                p[i] -= 2 * h; lm= f()[k]
                p[i] += h
                num = (lp - lm) / (2 * h)
                rel = abs(g[i] - num) / max(abs(g[i]), abs(num), 1e-8)
                najhorsie = max(najhorsie,rel)
    ok = najhorsie < tol                
    print(f"gradient_check: nahoršia relatívna chyba {najhorsie:.2e} -> {'OK' if ok else 'CHYBA'}")
    return ok