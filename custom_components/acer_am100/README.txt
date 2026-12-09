Integrazione custom Home Assistant per Acer Air Monitor AM100.

Funzioni:
- Lettura locale BLE degli annunci del dispositivo (manufacturer data 0x5211 e 0x5212).
- Lettura GATT della batteria standard, se esposta dal dispositivo.
- Sensori di qualità dell'aria, comfort e diagnostica.
- Select "Luminosità display" e "Avvisi sonori" per leggere e modificare le impostazioni del monitor.
- Switch "Sospensione automatica al buio" per abilitare/disabilitare la modalità basata sul sensore luminosità interno dell'AM100.
- Number "Sensibilità luminosa sospensione" con 10 livelli Acer (0-9). I livelli sono valori della scala dell'app, non lux fisici.

Controlli di configurazione verificati nell'APK Acer:
- Luminosità: Alta intensità (10), Bassa intensità (6), Spenta (0).
- Avvisi sonori: Muto (0), Molto insalubre (viola, 2), Insalubre (rosso, 1).
- Sospensione automatica: comando 0x0E sulla caratteristica di configurazione; byte 5 = sensibilità (0-9); byte 14 = flag di sospensione e modalità automatica basata sulla luce.
- Il firmware AM100 V2.03 segue il ramo Acer che utilizza changeSleepModeWithClock.
- Per la modalità basata sulla luce, l'integrazione non espone né modifica un timer. I quattro byte temporali già restituiti dal dispositivo (15-18) vengono preservati senza riscriverli. Il byte 8-9 viene valorizzato con ora/minuto UTC, come nel codice Acer; il byte di stato replica la codifica Acer (0 disattivo, 1 attivo fuori dalla fascia memorizzata, 2 attivo nella fascia memorizzata, più 0x10 per la modalità basata sulla luce).
- Il livello di sensibilità usa la stessa scala 0-9 del cursore dell'app Acer. Non è documentata una conversione di questi livelli in lux fisici.
- Modificare la sola sensibilità non cambia la modalità di sospensione: il nibble alto del byte 14 (modalità luce) viene preservato dallo stato letto dal dispositivo. L'attivazione dello switch imposta la modalità basata sulla luce; la disattivazione conserva la modalità corrente e azzera solo il flag di sospensione.
- Servizio GATT configurazione: 2dd62dfe-b55c-4d82-ac85-212f500b512e.
- Caratteristica configurazione: 335a5025-1a3a-4a6c-9565-eb924b0d982f.
- Pacchetti di scrittura di 20 byte: comando 0x0B con valore al byte 11 per la luminosità; comando 0x0D con valore al byte 13 per gli avvisi sonori; comando 0x0E per la sospensione automatica al buio.
- Il byte 19 è impostato a zero, come nella procedura dell'app quando salva queste impostazioni.
- La risposta di configurazione viene letta dalla stessa caratteristica: luminosità al byte 11, avvisi sonori al byte 13, soglia al byte 5, stato/modalità al byte 14 e dati temporali interni ai byte 15-18.

La lettura della configurazione avviene insieme alla lettura periodica della batteria (prima lettura alla prima rilevazione BLE, poi ogni 15 minuti). Dopo ogni modifica, l'integrazione legge nuovamente la configurazione e verifica che il dispositivo abbia restituito i valori richiesti.

Installazione:
1. Fai una copia di sicurezza della cartella config/custom_components/acer_am100.
2. Sostituisci la cartella acer_am100 con quella contenuta nello ZIP.
3. Riavvia Home Assistant.
4. Nella pagina del dispositivo Acer AM100 troverai i controlli di configurazione.

Note:
- I comandi vengono inviati solo quando modifichi un controllo.
- La sospensione automatica sfrutta il sensore di luminosità e la logica interna dell'AM100: Home Assistant non esegue automazioni in base alla luce e il monitor continua a gestire la funzione anche quando Home Assistant non è disponibile.
- Non sono stati aggiunti controlli per la programmazione oraria, il risparmio energetico o altre funzioni Sleep.
- La scrittura GATT richiede che il monitor sia raggiungibile tramite il Bluetooth Proxy/adapter di Home Assistant.
- Se il dispositivo non conferma il valore con la lettura successiva, l'entità conserva il valore letto e segnala l'errore negli attributi.

Dashboard:
- Card di esempio disponibile in dashboards/acer_am100_card.yaml nella cartella del repository (richiede il custom card "button-card" installato via HACS).
- Imposta entity sull'IAQ del tuo AM100. Le entità "qualità dell'aria" e "fonte principale di inquinamento" vengono rilevate automaticamente dallo stesso dispositivo; se il rilevamento non funziona, impostale nelle variabili quality_entity e source_entity.
- Gli ID entità dipendono dalla lingua e dal nome assegnato al dispositivo: sostituisci quelli di esempio con i tuoi.
