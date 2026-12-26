# Mail d’accueil locataire (production)

Usvegliu **ne gère pas SMTP lui‑même**. L’envoi repose sur Home Assistant : une intégration **SMTP** expose un service `notify.…`, et Usvegliu l’appelle à J−*n* (défaut J−2) avec le message d’accueil (lien Maison, Wi‑Fi, code porte si activé).

## 1. Brancher SMTP dans Home Assistant

1. **Paramètres → Appareils et services → Ajouter** → **SMTP**.
2. Remplir le serveur du domaine d’envoi (ex. Google Workspace, Microsoft 365, OVH, Sendinblue…).
3. Noter le service créé, souvent `notify.smtp` ou `notify.smtp_<nom>`.

Exemple `configuration.yaml` (si vous préférez le YAML) :

```yaml
notify:
  - name: smtp_usvegliu
    platform: smtp
    server: smtp.example.com
    port: 587
    sender: maison@example.com
    username: !secret smtp_user
    password: !secret smtp_password
    recipient: fallback@example.com   # ignoré si Usvegliu passe target=
    starttls: true
```

Le service devient alors `notify.smtp_usvegliu`.

## 2. Options Usvegliu

| Option | Rôle |
|--------|------|
| **Mail locataire (SMTP)** | Ex. `notify.smtp_usvegliu`. Vide = pas d’envoi auto (copie manuelle sur la Console). |
| **Jours avant le mail** | Défaut `2` (J−2). Les codes Wi‑Fi / porte sont déjà créés (avance calendrier, défaut J−3). |
| **Destinataire du mail** | `Locataire` · `Conciergerie` · `Locataire et conciergerie`. |
| **E-mail conciergerie** | Boîte fixe de l’organisme qui relaie. Obligatoire si destinataire ≠ locataire seul. |

### Destinataires

- **Locataire** — adresse personnelle lue dans la **description** (ou lieu) de l’événement calendrier. Les mails Airbnb / Booking / Vrbo sont ignorés.
- **Conciergerie** — envoi uniquement à l’adresse Options. Le corps reste le message guest ; une ligne *« À transmettre à … »* est ajoutée en tête pour le relais.
- **Les deux** — même texte au locataire (sans préfixe) + à la conciergerie (avec préfixe).

Sans adresse utilisable pour le mode choisi, Usvegliu n’envoie pas : le bloc **Message à envoyer** reste sur la Console.

## 3. Calendrier

- **Titre** = nom du locataire.
- **Description** = e-mail perso du guest (si envoi direct ou « les deux »).
- Sans e-mail guest et mode **Conciergerie** : l’envoi part quand même dès J−*n* (codes prêts).

## 4. Contrôle manuel

- Console → fiche séjour → **Message à envoyer** (copie).
- Bureau `/usvegliu/bureau` (mot de passe Options, sans compte Home Assistant) → même message, **Renvoyer le message**.
- Service `usvegliu.renvoyer_notification` : renvoie aussi le mail d’accueil (même si avant J−*n*), selon le destinataire configuré.

## 5. Checklist prod

1. SMTP HA OK (test manuel : *Outils de développement → Services → notify.…*).
2. Options Usvegliu : service + destinataire (+ e-mail conciergerie si besoin).
3. URL publique Maison (`guest_base_url`) renseignée pour un lien cliquable hors LAN.
4. Un séjour test avec mail (ou conciergerie) → attendre J−*n* ou appeler **Renvoyer notification**.
5. Vérifier le journal Usvegliu (`message_envoye` / `mail_accueil:…`).
