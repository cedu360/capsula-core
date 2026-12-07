// Chaves da carteira, calculadas NO NAVEGADOR. A seed nunca sai daqui.
//
// Antes, o login e todas as operações mandavam as 12 palavras para a API do nó.
// Agora o navegador:
//   - valida e gera a seed (BIP-39, lista oficial em inglês);
//   - deriva a chave da assinatura da Capsula, que assina as requisições e dá o
//     endereço CAPS (igual a crypto/capsula_assinatura.py);
//   - deriva a chave de trancar da Capsula (uma por época) e cifra/decifra as mensagens;
// e o nó recebe só chave pública, assinatura e mensagens já cifradas.
//
// Cada derivação é a mesma do Python (wallet/capsula_wallet.py,
// wallet/endereco.py, crypto/capsula_tranca.py, crypto/chat_crypto.py, crypto/chat_provas.py,
// auth/requisicao_assinada.py). tests/test_chaves_navegador.py confere que os
// dois lados chegam aos mesmos bytes.
//
// Usa o WebCrypto do navegador (PBKDF2, SHA, HKDF, AES-GCM) e nenhuma biblioteca
// de fora. A assinatura e a chave de trancar da Capsula precisam do SHAKE-256,
// que o WebCrypto não oferece: ele e as duas contas estão escritos aqui, e os
// testes conferem byte a byte com o Python. Não há curva elíptica neste arquivo.
(function (raiz) {
  "use strict";

  var PALAVRAS = "abandon ability able about above absent absorb abstract absurd abuse access accident account accuse achieve acid acoustic acquire across act action actor actress actual adapt add addict address adjust admit adult advance advice aerobic affair afford afraid again age agent agree ahead aim air airport aisle alarm album alcohol alert alien all alley allow almost alone alpha already also alter always amateur amazing among amount amused analyst anchor ancient anger angle angry animal ankle announce annual another answer antenna antique anxiety any apart apology appear apple approve april arch arctic area arena argue arm armed armor army around arrange arrest arrive arrow art artefact artist artwork ask aspect assault asset assist assume asthma athlete atom attack attend attitude attract auction audit august aunt author auto autumn average avocado avoid awake aware away awesome awful awkward axis baby bachelor bacon badge bag balance balcony ball bamboo banana banner bar barely bargain barrel base basic basket battle beach bean beauty because become beef before begin behave behind believe below belt bench benefit best betray better between beyond bicycle bid bike bind biology bird birth bitter black blade blame blanket blast bleak bless blind blood blossom blouse blue blur blush board boat body boil bomb bone bonus book boost border boring borrow boss bottom bounce box boy bracket brain brand brass brave bread breeze brick bridge brief bright bring brisk broccoli broken bronze broom brother brown brush bubble buddy budget buffalo build bulb bulk bullet bundle bunker burden burger burst bus business busy butter buyer buzz cabbage cabin cable cactus cage cake call calm camera camp can canal cancel candy cannon canoe canvas canyon capable capital captain car carbon card cargo carpet carry cart case cash casino castle casual cat catalog catch category cattle caught cause caution cave ceiling celery cement census century cereal certain chair chalk champion change chaos chapter charge chase chat cheap check cheese chef cherry chest chicken chief child chimney choice choose chronic chuckle chunk churn cigar cinnamon circle citizen city civil claim clap clarify claw clay clean clerk clever click client cliff climb clinic clip clock clog close cloth cloud clown club clump cluster clutch coach coast coconut code coffee coil coin collect color column combine come comfort comic common company concert conduct confirm congress connect consider control convince cook cool copper copy coral core corn correct cost cotton couch country couple course cousin cover coyote crack cradle craft cram crane crash crater crawl crazy cream credit creek crew cricket crime crisp critic crop cross crouch crowd crucial cruel cruise crumble crunch crush cry crystal cube culture cup cupboard curious current curtain curve cushion custom cute cycle dad damage damp dance danger daring dash daughter dawn day deal debate debris decade december decide decline decorate decrease deer defense define defy degree delay deliver demand demise denial dentist deny depart depend deposit depth deputy derive describe desert design desk despair destroy detail detect develop device devote diagram dial diamond diary dice diesel diet differ digital dignity dilemma dinner dinosaur direct dirt disagree discover disease dish dismiss disorder display distance divert divide divorce dizzy doctor document dog doll dolphin domain donate donkey donor door dose double dove draft dragon drama drastic draw dream dress drift drill drink drip drive drop drum dry duck dumb dune during dust dutch duty dwarf dynamic eager eagle early earn earth easily east easy echo ecology economy edge edit educate effort egg eight either elbow elder electric elegant element elephant elevator elite else embark embody embrace emerge emotion employ empower empty enable enact end endless endorse enemy energy enforce engage engine enhance enjoy enlist enough enrich enroll ensure enter entire entry envelope episode equal equip era erase erode erosion error erupt escape essay essence estate eternal ethics evidence evil evoke evolve exact example excess exchange excite exclude excuse execute exercise exhaust exhibit exile exist exit exotic expand expect expire explain expose express extend extra eye eyebrow fabric face faculty fade faint faith fall false fame family famous fan fancy fantasy farm fashion fat fatal father fatigue fault favorite feature february federal fee feed feel female fence festival fetch fever few fiber fiction field figure file film filter final find fine finger finish fire firm first fiscal fish fit fitness fix flag flame flash flat flavor flee flight flip float flock floor flower fluid flush fly foam focus fog foil fold follow food foot force forest forget fork fortune forum forward fossil foster found fox fragile frame frequent fresh friend fringe frog front frost frown frozen fruit fuel fun funny furnace fury future gadget gain galaxy gallery game gap garage garbage garden garlic garment gas gasp gate gather gauge gaze general genius genre gentle genuine gesture ghost giant gift giggle ginger giraffe girl give glad glance glare glass glide glimpse globe gloom glory glove glow glue goat goddess gold good goose gorilla gospel gossip govern gown grab grace grain grant grape grass gravity great green grid grief grit grocery group grow grunt guard guess guide guilt guitar gun gym habit hair half hammer hamster hand happy harbor hard harsh harvest hat have hawk hazard head health heart heavy hedgehog height hello helmet help hen hero hidden high hill hint hip hire history hobby hockey hold hole holiday hollow home honey hood hope horn horror horse hospital host hotel hour hover hub huge human humble humor hundred hungry hunt hurdle hurry hurt husband hybrid ice icon idea identify idle ignore ill illegal illness image imitate immense immune impact impose improve impulse inch include income increase index indicate indoor industry infant inflict inform inhale inherit initial inject injury inmate inner innocent input inquiry insane insect inside inspire install intact interest into invest invite involve iron island isolate issue item ivory jacket jaguar jar jazz jealous jeans jelly jewel job join joke journey joy judge juice jump jungle junior junk just kangaroo keen keep ketchup key kick kid kidney kind kingdom kiss kit kitchen kite kitten kiwi knee knife knock know lab label labor ladder lady lake lamp language laptop large later latin laugh laundry lava law lawn lawsuit layer lazy leader leaf learn leave lecture left leg legal legend leisure lemon lend length lens leopard lesson letter level liar liberty library license life lift light like limb limit link lion liquid list little live lizard load loan lobster local lock logic lonely long loop lottery loud lounge love loyal lucky luggage lumber lunar lunch luxury lyrics machine mad magic magnet maid mail main major make mammal man manage mandate mango mansion manual maple marble march margin marine market marriage mask mass master match material math matrix matter maximum maze meadow mean measure meat mechanic medal media melody melt member memory mention menu mercy merge merit merry mesh message metal method middle midnight milk million mimic mind minimum minor minute miracle mirror misery miss mistake mix mixed mixture mobile model modify mom moment monitor monkey monster month moon moral more morning mosquito mother motion motor mountain mouse move movie much muffin mule multiply muscle museum mushroom music must mutual myself mystery myth naive name napkin narrow nasty nation nature near neck need negative neglect neither nephew nerve nest net network neutral never news next nice night noble noise nominee noodle normal north nose notable note nothing notice novel now nuclear number nurse nut oak obey object oblige obscure observe obtain obvious occur ocean october odor off offer office often oil okay old olive olympic omit once one onion online only open opera opinion oppose option orange orbit orchard order ordinary organ orient original orphan ostrich other outdoor outer output outside oval oven over own owner oxygen oyster ozone pact paddle page pair palace palm panda panel panic panther paper parade parent park parrot party pass patch path patient patrol pattern pause pave payment peace peanut pear peasant pelican pen penalty pencil people pepper perfect permit person pet phone photo phrase physical piano picnic picture piece pig pigeon pill pilot pink pioneer pipe pistol pitch pizza place planet plastic plate play please pledge pluck plug plunge poem poet point polar pole police pond pony pool popular portion position possible post potato pottery poverty powder power practice praise predict prefer prepare present pretty prevent price pride primary print priority prison private prize problem process produce profit program project promote proof property prosper protect proud provide public pudding pull pulp pulse pumpkin punch pupil puppy purchase purity purpose purse push put puzzle pyramid quality quantum quarter question quick quit quiz quote rabbit raccoon race rack radar radio rail rain raise rally ramp ranch random range rapid rare rate rather raven raw razor ready real reason rebel rebuild recall receive recipe record recycle reduce reflect reform refuse region regret regular reject relax release relief rely remain remember remind remove render renew rent reopen repair repeat replace report require rescue resemble resist resource response result retire retreat return reunion reveal review reward rhythm rib ribbon rice rich ride ridge rifle right rigid ring riot ripple risk ritual rival river road roast robot robust rocket romance roof rookie room rose rotate rough round route royal rubber rude rug rule run runway rural sad saddle sadness safe sail salad salmon salon salt salute same sample sand satisfy satoshi sauce sausage save say scale scan scare scatter scene scheme school science scissors scorpion scout scrap screen script scrub sea search season seat second secret section security seed seek segment select sell seminar senior sense sentence series service session settle setup seven shadow shaft shallow share shed shell sheriff shield shift shine ship shiver shock shoe shoot shop short shoulder shove shrimp shrug shuffle shy sibling sick side siege sight sign silent silk silly silver similar simple since sing siren sister situate six size skate sketch ski skill skin skirt skull slab slam sleep slender slice slide slight slim slogan slot slow slush small smart smile smoke smooth snack snake snap sniff snow soap soccer social sock soda soft solar soldier solid solution solve someone song soon sorry sort soul sound soup source south space spare spatial spawn speak special speed spell spend sphere spice spider spike spin spirit split spoil sponsor spoon sport spot spray spread spring spy square squeeze squirrel stable stadium staff stage stairs stamp stand start state stay steak steel stem step stereo stick still sting stock stomach stone stool story stove strategy street strike strong struggle student stuff stumble style subject submit subway success such sudden suffer sugar suggest suit summer sun sunny sunset super supply supreme sure surface surge surprise surround survey suspect sustain swallow swamp swap swarm swear sweet swift swim swing switch sword symbol symptom syrup system table tackle tag tail talent talk tank tape target task taste tattoo taxi teach team tell ten tenant tennis tent term test text thank that theme then theory there they thing this thought three thrive throw thumb thunder ticket tide tiger tilt timber time tiny tip tired tissue title toast tobacco today toddler toe together toilet token tomato tomorrow tone tongue tonight tool tooth top topic topple torch tornado tortoise toss total tourist toward tower town toy track trade traffic tragic train transfer trap trash travel tray treat tree trend trial tribe trick trigger trim trip trophy trouble truck true truly trumpet trust truth try tube tuition tumble tuna tunnel turkey turn turtle twelve twenty twice twin twist two type typical ugly umbrella unable unaware uncle uncover under undo unfair unfold unhappy uniform unique unit universe unknown unlock until unusual unveil update upgrade uphold upon upper upset urban urge usage use used useful useless usual utility vacant vacuum vague valid valley valve van vanish vapor various vast vault vehicle velvet vendor venture venue verb verify version very vessel veteran viable vibrant vicious victory video view village vintage violin virtual virus visa visit visual vital vivid vocal voice void volcano volume vote voyage wage wagon wait walk wall walnut want warfare warm warrior wash wasp waste water wave way wealth weapon wear weasel weather web wedding weekend weird welcome west wet whale what wheat wheel when where whip whisper wide width wife wild will win window wine wing wink winner winter wire wisdom wise wish witness wolf woman wonder wood wool word work world worry worth wrap wreck wrestle wrist write wrong yard year yellow you young youth zebra zero zone zoo".split(" ");
  var INDICE = Object.create(null);
  PALAVRAS.forEach(function (p, i) { INDICE[p] = i; });

  var te = new TextEncoder();
  var sub = raiz.crypto.subtle;

  function hex(buf) {
    return Array.prototype.map.call(new Uint8Array(buf), function (b) {
      return ("0" + b.toString(16)).slice(-2);
    }).join("");
  }
  function deHex(h) {
    if (typeof h !== "string" || !/^([0-9a-f]{2})*$/i.test(h)) throw new Error("hex inválido");
    var out = new Uint8Array(h.length / 2);
    for (var i = 0; i < out.length; i++) out[i] = parseInt(h.substr(i * 2, 2), 16);
    return out;
  }
  function juntar() {
    var partes = Array.prototype.map.call(arguments, function (a) {
      return typeof a === "string" ? te.encode(a) : new Uint8Array(a);
    });
    var total = partes.reduce(function (n, p) { return n + p.length; }, 0);
    var out = new Uint8Array(total), pos = 0;
    partes.forEach(function (p) { out.set(p, pos); pos += p.length; });
    return out;
  }
  function b64urlParaBytes(s) {
    var b = atob(s.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((s.length + 3) % 4));
    return Uint8Array.from(b, function (c) { return c.charCodeAt(0); });
  }
  function sha256(bytes) { return sub.digest("SHA-256", bytes).then(function (b) { return new Uint8Array(b); }); }


  // ---------------------------------------------------------------------------
  // SHAKE-256 (Keccak), com saída curta (até 136 bytes): é o que a assinatura usa
  // ---------------------------------------------------------------------------

  var RC_LO = new Int32Array(24), RC_HI = new Int32Array(24);
  (function () {
    var r = 1, i, j;
    for (i = 0; i < 24; i++) {
      var lo = 0, hi = 0;
      for (j = 0; j < 7; j++) {
        r = ((r << 1) ^ ((r >> 7) * 0x71)) & 0xff;
        if (r & 2) { var bit = (1 << j) - 1; if (bit < 32) lo |= (1 << bit); else hi |= (1 << (bit - 32)); }
      }
      RC_LO[i] = lo; RC_HI[i] = hi;
    }
  })();
  var KS = new Int32Array(50);

  // keccak-f[1600] desenrolado (cada palavra de 64 bits em duas metades de 32): a assinatura
  // faz centenas de milhares de misturas, e a versão com laços era 3 a 4 vezes mais lenta.
  // Gerado por programa; os vetores de tests/vetores_assinatura.json conferem a conta.
  function keccakF(s) {
    var a0 = s[0], a1 = s[1], a2 = s[2], a3 = s[3], a4 = s[4], a5 = s[5], a6 = s[6], a7 = s[7], a8 = s[8], a9 = s[9], a10 = s[10], a11 = s[11], a12 = s[12], a13 = s[13], a14 = s[14], a15 = s[15], a16 = s[16], a17 = s[17], a18 = s[18], a19 = s[19], a20 = s[20], a21 = s[21], a22 = s[22], a23 = s[23], a24 = s[24], a25 = s[25], a26 = s[26], a27 = s[27], a28 = s[28], a29 = s[29], a30 = s[30], a31 = s[31], a32 = s[32], a33 = s[33], a34 = s[34], a35 = s[35], a36 = s[36], a37 = s[37], a38 = s[38], a39 = s[39], a40 = s[40], a41 = s[41], a42 = s[42], a43 = s[43], a44 = s[44], a45 = s[45], a46 = s[46], a47 = s[47], a48 = s[48], a49 = s[49];
    var c0, c1, c2, c3, c4, c5, c6, c7, c8, c9, b0, b1, b2, b3, b4, b5, b6, b7, b8, b9, b10, b11, b12, b13, b14, b15, b16, b17, b18, b19, b20, b21, b22, b23, b24, b25, b26, b27, b28, b29, b30, b31, b32, b33, b34, b35, b36, b37, b38, b39, b40, b41, b42, b43, b44, b45, b46, b47, b48, b49, t;
    for (var r = 0; r < 24; r++) {
      c0 = a0 ^ a10 ^ a20 ^ a30 ^ a40; c1 = a1 ^ a11 ^ a21 ^ a31 ^ a41;
      c2 = a2 ^ a12 ^ a22 ^ a32 ^ a42; c3 = a3 ^ a13 ^ a23 ^ a33 ^ a43;
      c4 = a4 ^ a14 ^ a24 ^ a34 ^ a44; c5 = a5 ^ a15 ^ a25 ^ a35 ^ a45;
      c6 = a6 ^ a16 ^ a26 ^ a36 ^ a46; c7 = a7 ^ a17 ^ a27 ^ a37 ^ a47;
      c8 = a8 ^ a18 ^ a28 ^ a38 ^ a48; c9 = a9 ^ a19 ^ a29 ^ a39 ^ a49;
      t = c8 ^ ((c2 << 1) | (c3 >>> 31)); a0 ^= t; a10 ^= t; a20 ^= t; a30 ^= t; a40 ^= t;
      t = c9 ^ ((c3 << 1) | (c2 >>> 31)); a1 ^= t; a11 ^= t; a21 ^= t; a31 ^= t; a41 ^= t;
      t = c0 ^ ((c4 << 1) | (c5 >>> 31)); a2 ^= t; a12 ^= t; a22 ^= t; a32 ^= t; a42 ^= t;
      t = c1 ^ ((c5 << 1) | (c4 >>> 31)); a3 ^= t; a13 ^= t; a23 ^= t; a33 ^= t; a43 ^= t;
      t = c2 ^ ((c6 << 1) | (c7 >>> 31)); a4 ^= t; a14 ^= t; a24 ^= t; a34 ^= t; a44 ^= t;
      t = c3 ^ ((c7 << 1) | (c6 >>> 31)); a5 ^= t; a15 ^= t; a25 ^= t; a35 ^= t; a45 ^= t;
      t = c4 ^ ((c8 << 1) | (c9 >>> 31)); a6 ^= t; a16 ^= t; a26 ^= t; a36 ^= t; a46 ^= t;
      t = c5 ^ ((c9 << 1) | (c8 >>> 31)); a7 ^= t; a17 ^= t; a27 ^= t; a37 ^= t; a47 ^= t;
      t = c6 ^ ((c0 << 1) | (c1 >>> 31)); a8 ^= t; a18 ^= t; a28 ^= t; a38 ^= t; a48 ^= t;
      t = c7 ^ ((c1 << 1) | (c0 >>> 31)); a9 ^= t; a19 ^= t; a29 ^= t; a39 ^= t; a49 ^= t;
      b0 = a0; b1 = a1;
      b32 = (a11 << 4) | (a10 >>> 28); b33 = (a10 << 4) | (a11 >>> 28);
      b14 = (a20 << 3) | (a21 >>> 29); b15 = (a21 << 3) | (a20 >>> 29);
      b46 = (a31 << 9) | (a30 >>> 23); b47 = (a30 << 9) | (a31 >>> 23);
      b28 = (a40 << 18) | (a41 >>> 14); b29 = (a41 << 18) | (a40 >>> 14);
      b20 = (a2 << 1) | (a3 >>> 31); b21 = (a3 << 1) | (a2 >>> 31);
      b2 = (a13 << 12) | (a12 >>> 20); b3 = (a12 << 12) | (a13 >>> 20);
      b34 = (a22 << 10) | (a23 >>> 22); b35 = (a23 << 10) | (a22 >>> 22);
      b16 = (a33 << 13) | (a32 >>> 19); b17 = (a32 << 13) | (a33 >>> 19);
      b48 = (a42 << 2) | (a43 >>> 30); b49 = (a43 << 2) | (a42 >>> 30);
      b40 = (a5 << 30) | (a4 >>> 2); b41 = (a4 << 30) | (a5 >>> 2);
      b22 = (a14 << 6) | (a15 >>> 26); b23 = (a15 << 6) | (a14 >>> 26);
      b4 = (a25 << 11) | (a24 >>> 21); b5 = (a24 << 11) | (a25 >>> 21);
      b36 = (a34 << 15) | (a35 >>> 17); b37 = (a35 << 15) | (a34 >>> 17);
      b18 = (a45 << 29) | (a44 >>> 3); b19 = (a44 << 29) | (a45 >>> 3);
      b10 = (a6 << 28) | (a7 >>> 4); b11 = (a7 << 28) | (a6 >>> 4);
      b42 = (a17 << 23) | (a16 >>> 9); b43 = (a16 << 23) | (a17 >>> 9);
      b24 = (a26 << 25) | (a27 >>> 7); b25 = (a27 << 25) | (a26 >>> 7);
      b6 = (a36 << 21) | (a37 >>> 11); b7 = (a37 << 21) | (a36 >>> 11);
      b38 = (a47 << 24) | (a46 >>> 8); b39 = (a46 << 24) | (a47 >>> 8);
      b30 = (a8 << 27) | (a9 >>> 5); b31 = (a9 << 27) | (a8 >>> 5);
      b12 = (a18 << 20) | (a19 >>> 12); b13 = (a19 << 20) | (a18 >>> 12);
      b44 = (a29 << 7) | (a28 >>> 25); b45 = (a28 << 7) | (a29 >>> 25);
      b26 = (a38 << 8) | (a39 >>> 24); b27 = (a39 << 8) | (a38 >>> 24);
      b8 = (a48 << 14) | (a49 >>> 18); b9 = (a49 << 14) | (a48 >>> 18);
      a0 = b0 ^ (~b2 & b4); a1 = b1 ^ (~b3 & b5);
      a2 = b2 ^ (~b4 & b6); a3 = b3 ^ (~b5 & b7);
      a4 = b4 ^ (~b6 & b8); a5 = b5 ^ (~b7 & b9);
      a6 = b6 ^ (~b8 & b0); a7 = b7 ^ (~b9 & b1);
      a8 = b8 ^ (~b0 & b2); a9 = b9 ^ (~b1 & b3);
      a10 = b10 ^ (~b12 & b14); a11 = b11 ^ (~b13 & b15);
      a12 = b12 ^ (~b14 & b16); a13 = b13 ^ (~b15 & b17);
      a14 = b14 ^ (~b16 & b18); a15 = b15 ^ (~b17 & b19);
      a16 = b16 ^ (~b18 & b10); a17 = b17 ^ (~b19 & b11);
      a18 = b18 ^ (~b10 & b12); a19 = b19 ^ (~b11 & b13);
      a20 = b20 ^ (~b22 & b24); a21 = b21 ^ (~b23 & b25);
      a22 = b22 ^ (~b24 & b26); a23 = b23 ^ (~b25 & b27);
      a24 = b24 ^ (~b26 & b28); a25 = b25 ^ (~b27 & b29);
      a26 = b26 ^ (~b28 & b20); a27 = b27 ^ (~b29 & b21);
      a28 = b28 ^ (~b20 & b22); a29 = b29 ^ (~b21 & b23);
      a30 = b30 ^ (~b32 & b34); a31 = b31 ^ (~b33 & b35);
      a32 = b32 ^ (~b34 & b36); a33 = b33 ^ (~b35 & b37);
      a34 = b34 ^ (~b36 & b38); a35 = b35 ^ (~b37 & b39);
      a36 = b36 ^ (~b38 & b30); a37 = b37 ^ (~b39 & b31);
      a38 = b38 ^ (~b30 & b32); a39 = b39 ^ (~b31 & b33);
      a40 = b40 ^ (~b42 & b44); a41 = b41 ^ (~b43 & b45);
      a42 = b42 ^ (~b44 & b46); a43 = b43 ^ (~b45 & b47);
      a44 = b44 ^ (~b46 & b48); a45 = b45 ^ (~b47 & b49);
      a46 = b46 ^ (~b48 & b40); a47 = b47 ^ (~b49 & b41);
      a48 = b48 ^ (~b40 & b42); a49 = b49 ^ (~b41 & b43);
      a0 ^= RC_LO[r]; a1 ^= RC_HI[r];
    }
    s[0] = a0; s[1] = a1; s[2] = a2; s[3] = a3; s[4] = a4; s[5] = a5; s[6] = a6; s[7] = a7; s[8] = a8; s[9] = a9; s[10] = a10; s[11] = a11; s[12] = a12; s[13] = a13; s[14] = a14; s[15] = a15; s[16] = a16; s[17] = a17; s[18] = a18; s[19] = a19; s[20] = a20; s[21] = a21; s[22] = a22; s[23] = a23; s[24] = a24; s[25] = a25; s[26] = a26; s[27] = a27; s[28] = a28; s[29] = a29; s[30] = a30; s[31] = a31; s[32] = a32; s[33] = a33; s[34] = a34; s[35] = a35; s[36] = a36; s[37] = a37; s[38] = a38; s[39] = a39; s[40] = a40; s[41] = a41; s[42] = a42; s[43] = a43; s[44] = a44; s[45] = a45; s[46] = a46; s[47] = a47; s[48] = a48; s[49] = a49;
  }

  // SHAKE-256 de `n` bytes de `m`; saída de `saida` bytes (32 se não disser, no máximo 136)
  function shake256(m, n, saida) {
    if (n === undefined) n = m.length;
    if (saida === undefined) saida = 32;
    var s = KS, i, k, pos = 0, TAXA = 136;
    s.fill(0);
    while (n - pos >= TAXA) {
      for (k = 0; k < TAXA; k++) s[k >> 2] ^= m[pos + k] << (8 * (k & 3));
      keccakF(s); pos += TAXA;
    }
    for (k = 0; pos + k < n; k++) s[k >> 2] ^= m[pos + k] << (8 * (k & 3));
    s[k >> 2] ^= 0x1f << (8 * (k & 3));
    s[(TAXA - 1) >> 2] ^= 0x80 << (8 * ((TAXA - 1) & 3));
    keccakF(s);
    var out = new Uint8Array(saida);
    for (i = 0; i < saida; i++) out[i] = (s[i >> 2] >>> (8 * (i & 3))) & 0xff;
    return out;
  }

  // ---------------------------------------------------------------------------
  // Assinatura da Capsula, SEM CONTADOR: correntes de uso único, árvores de pais
  // e filhos em camadas, folha sorteada pela mensagem e floresta de poucas vezes.
  // Mesma conta, byte a byte, de crypto/capsula_assinatura.py (leia lá o desenho).
  // ---------------------------------------------------------------------------

  var A_W = 16, A_PUB = 32;
  function fazNivel(nome, n, h, d, a, k) {
    var hl = h / d, correntes = 2 * n + 3;
    return Object.freeze({ nome: nome, n: n, h: h, d: d, a: a, k: k, hl: hl, correntes: correntes,
      cabecalho: new Uint8Array([n, h, d, a, k]),
      tamanho: 5 + n * (3 + k * (a + 1) + d * (correntes + hl)) });
  }
  var NIVEIS = {
    rapida: fazNivel("rapida", 16, 66, 22, 6, 33),     // 17.125 bytes
    media: fazNivel("media", 24, 66, 22, 8, 33),       // 35.717 bytes
    forte: fazNivel("forte", 32, 68, 17, 9, 35),       // 49.925 bytes
  };
  var NIVEL_PADRAO = NIVEIS.forte;                     // o nível das carteiras da rede
  function nivelDoCabecalho(b) {
    for (var nome in NIVEIS) {
      var c = NIVEIS[nome].cabecalho;
      if (b.length >= 5 && b[0] === c[0] && b[1] === c[1] && b[2] === c[2] && b[3] === c[3] && b[4] === c[4]) return NIVEIS[nome];
    }
    return null;
  }

  var T_CORRENTE = 0, T_PONTA = 1, T_PAI = 2, T_FSEGREDO = 3, T_FFOLHA = 4, T_FPAI = 5, T_FRAIZ = 6;

  function rot(rotulo) { var r = te.encode(rotulo), o = new Uint8Array(1 + r.length); o[0] = r.length; o.set(r, 1); return o; }
  function be4(buf, pos, x) { buf[pos] = (x >>> 24) & 255; buf[pos + 1] = (x >>> 16) & 255; buf[pos + 2] = (x >>> 8) & 255; buf[pos + 3] = x & 255; }
  // número da árvore (BigInt, até 64 bits) em 8 bytes
  function arv8(arvore) {
    var o = new Uint8Array(8), x = BigInt(arvore);
    for (var i = 7; i >= 0; i--) { o[i] = Number(x & 255n); x >>= 8n; }
    return o;
  }
  // endereço dentro das misturas: camada, árvore, tipo, x, y, z (22 bytes)
  function poeEnder(buf, pos, camada, a8, tipo, x, y, z) {
    buf[pos] = camada; buf.set(a8, pos + 1); buf[pos + 9] = tipo;
    be4(buf, pos + 10, x); be4(buf, pos + 14, y); be4(buf, pos + 18, z);
  }
  function be32(x) { var o = new Uint8Array(4); be4(o, 0, x); return o; }
  function passosDe(dados) {
    var d = [], falta = 0, i;
    for (i = 0; i < dados.length; i++) { d.push(dados[i] >> 4, dados[i] & 15); }
    for (i = 0; i < d.length; i++) falta += A_W - 1 - d[i];
    d.push((falta >> 8) & 15, (falta >> 4) & 15, falta & 15);
    return d;
  }
  function publicaDe(nivel, ident, topo) {
    return shake256(juntar(rot("endereco"), nivel.cabecalho, ident, topo), undefined, A_PUB);
  }

  // As misturas públicas de uma chave: todas levam o identificador dela.
  function Misturas(nivel, ident) {
    var n = nivel.n;
    var preCorrente = juntar(rot("corrente"), ident);
    var bufC = new Uint8Array(preCorrente.length + 22 + n), posC = preCorrente.length;
    bufC.set(preCorrente, 0);

    // [rótulo][ident][endereço][partes...]
    this.H = function (rotulo, camada, a8, tipo, x, y, z, partes) {
      var r = rot(rotulo), total = r.length + n + 22, i;
      for (i = 0; i < partes.length; i++) total += partes[i].length;
      var buf = new Uint8Array(total), pos = r.length + n + 22;
      buf.set(r, 0); buf.set(ident, r.length);
      poeEnder(buf, r.length + n, camada, a8, tipo, x, y, z);
      for (i = 0; i < partes.length; i++) { buf.set(partes[i], pos); pos += partes[i].length; }
      return shake256(buf, total, n);
    };
    // anda a corrente `i` da folha, do passo `de` por `passos` passos
    this.andar = function (valor, de, passos, camada, a8, folha, i) {
      poeEnder(bufC, posC, camada, a8, T_CORRENTE, folha, i, 0);
      bufC.set(valor, posC + 22);
      for (var j = de; j < de + passos; j++) { bufC[posC + 21] = j; bufC.set(shake256(bufC, bufC.length, n), posC + 22); }
      return bufC.slice(posC + 22, posC + 22 + n);
    };
    // da mensagem saem: um segredo de cada árvore da floresta, a árvore e a folha
    this.sortear = function (R, topo, dados) {
      var bitsF = nivel.k * nivel.a, bytesF = Math.ceil(bitsF / 8), bytesH = Math.ceil(nivel.h / 8);
      var md = shake256(juntar(rot("msg"), nivel.cabecalho, R, ident, topo, dados), undefined, bytesF + bytesH);
      var indices = [], t, b, v, bit = 0;
      for (t = 0; t < nivel.k; t++) {
        v = 0;
        for (b = 0; b < nivel.a; b++, bit++) v = (v << 1) | ((md[bit >> 3] >> (7 - (bit & 7))) & 1);
        indices.push(v);
      }
      var lugar = 0n;
      for (b = bytesF; b < bytesF + bytesH; b++) lugar = (lugar << 8n) | BigInt(md[b]);
      lugar &= (1n << BigInt(nivel.h)) - 1n;
      var hl = BigInt(nivel.hl);
      return { indices: indices, arvore: lugar >> hl, folha: Number(lugar & ((1n << hl) - 1n)) };
    };
  }

  // Chave de assinatura: a semente de 32 bytes e o nível. Não guarda mais nada.
  function ChaveCapsula(semente, nivel) {
    nivel = nivel || NIVEL_PADRAO;
    var n = nivel.n, hl = nivel.hl, mascara = (1n << BigInt(hl)) - 1n;
    var ident = shake256(juntar(rot("id"), semente), undefined, n);
    var m = new Misturas(nivel, ident);
    var preSeg = juntar(rot("segredo"), ident), preFSeg = juntar(rot("fsegredo"), ident);
    var bufS = new Uint8Array(preSeg.length + 22 + 32), bufF = new Uint8Array(preFSeg.length + 22 + 32);
    bufS.set(preSeg, 0); bufS.set(semente, preSeg.length + 22);
    bufF.set(preFSeg, 0); bufF.set(semente, preFSeg.length + 22);
    var guardadas = {}, quantas = 0;          // (camada:árvore) -> folhas: as árvores de cima se repetem

    function segredo(camada, a8, folha, i) {
      poeEnder(bufS, preSeg.length, camada, a8, T_CORRENTE, folha, i, 0);
      return shake256(bufS, bufS.length, n);
    }
    function folhaDe(camada, a8, folha) {
      var pontas = [];
      for (var i = 0; i < nivel.correntes; i++) pontas.push(m.andar(segredo(camada, a8, folha, i), 0, A_W - 1, camada, a8, folha, i));
      return m.H("ponta", camada, a8, T_PONTA, folha, 0, 0, pontas);
    }
    // topo de uma árvore de pais e filhos e, se pedido, o caminho de uma folha
    function arvoreDe(camada, arvore, folha) {
      var a8 = arv8(arvore), chave = camada + ":" + arvore, niv = guardadas[chave], f, i;
      if (!niv) {
        niv = [];
        for (f = 0; f < (1 << hl); f++) niv.push(folhaDe(camada, a8, f));
        if (camada >= nivel.d - 3) {
          if (quantas >= 512) { guardadas = {}; quantas = 0; }
          guardadas[chave] = niv; quantas++;
        }
      }
      var caminho = [], idx = folha;
      for (var altura = 0; altura < hl; altura++) {
        if (idx !== null && idx !== undefined) { caminho.push(niv[idx ^ 1]); idx >>= 1; }
        var cima = [];
        for (i = 0; i < niv.length / 2; i++) cima.push(m.H("pai", camada, a8, T_PAI, altura, i, 0, [niv[2 * i], niv[2 * i + 1]]));
        niv = cima;
      }
      return { topo: niv[0], caminho: caminho };
    }
    function floresta(indices, a8, folha) {
      var pedacos = [], raizes = [], t, i, j;
      for (t = 0; t < indices.length; t++) {
        var segredos = [], niv = [];
        for (i = 0; i < (1 << nivel.a); i++) {
          poeEnder(bufF, preFSeg.length, 0, a8, T_FSEGREDO, folha, t, i);
          segredos.push(shake256(bufF, bufF.length, n));
          niv.push(m.H("ffolha", 0, a8, T_FFOLHA, folha, t, i, [segredos[i]]));
        }
        pedacos.push(segredos[indices[t]]);
        i = indices[t];
        for (var altura = 0; altura < nivel.a; altura++) {
          pedacos.push(niv[i ^ 1]); i >>= 1;
          var cima = [];
          for (j = 0; j < niv.length / 2; j++) cima.push(m.H("fpai", 0, a8, T_FPAI, folha, t * 64 + altura, j, [niv[2 * j], niv[2 * j + 1]]));
          niv = cima;
        }
        raizes.push(niv[0]);
      }
      return { pedacos: pedacos, raiz: m.H("fraiz", 0, a8, T_FRAIZ, folha, 0, 0, raizes) };
    }

    var topo = arvoreDe(nivel.d - 1, 0n, null).topo;
    this.nivel = nivel;
    this.publica = publicaDe(nivel, ident, topo);

    // Passos de uma assinatura. `entre` (opcional) é chamado entre uma camada e outra.
    function comecar(dados) {
      var R = shake256(juntar(rot("sorteio"), semente, ident, dados), undefined, n);
      var s = m.sortear(R, topo, dados);
      var fl = floresta(s.indices, arv8(s.arvore), s.folha);
      return { partes: [nivel.cabecalho, ident, topo, R].concat(fl.pedacos), raiz: fl.raiz, arvore: s.arvore, folha: s.folha, camada: 0 };
    }
    function umaCamada(e) {
      var a8 = arv8(e.arvore), passos = passosDe(e.raiz), i;
      for (i = 0; i < nivel.correntes; i++) e.partes.push(m.andar(segredo(e.camada, a8, e.folha, i), 0, passos[i], e.camada, a8, e.folha, i));
      var a = arvoreDe(e.camada, e.arvore, e.folha);
      e.partes = e.partes.concat(a.caminho);
      e.raiz = a.topo;
      e.folha = Number(e.arvore & mascara); e.arvore >>= BigInt(hl);
      e.camada++;
    }
    this.assinar = function (dados) {
      var e = comecar(dados);
      while (e.camada < nivel.d) umaCamada(e);
      return juntar.apply(null, e.partes);
    };
    // A mesma assinatura, soltando a tela entre uma camada e outra (leva 1 a 2 segundos).
    this.assinarAosPoucos = function (dados) {
      var e = comecar(dados);
      return new Promise(function (resolve, reject) {
        function passo() {
          try {
            var ate = Date.now() + 40;
            while (e.camada < nivel.d && Date.now() < ate) umaCamada(e);
            if (e.camada < nivel.d) setTimeout(passo, 0); else resolve(juntar.apply(null, e.partes));
          } catch (erro) { reject(erro); }
        }
        setTimeout(passo, 0);
      });
    };
  }

  function conferirCapsula(publica, dados, assinatura) {
    try {
      var nivel = nivelDoCabecalho(assinatura);
      if (!nivel || publica.length !== A_PUB || assinatura.length !== nivel.tamanho) return false;
      var n = nivel.n, pos = 5, t, i, altura, no, idx, irmao;
      function ler() { pos += n; return assinatura.slice(pos - n, pos); }
      var ident = ler(), topo = ler();
      if (hex(publicaDe(nivel, ident, topo)) !== hex(publica)) return false;
      var m = new Misturas(nivel, ident), R = ler();
      var s = m.sortear(R, topo, dados), arvore = s.arvore, folha = s.folha, a8 = arv8(arvore), raizes = [];
      for (t = 0; t < nivel.k; t++) {
        idx = s.indices[t];
        no = m.H("ffolha", 0, a8, T_FFOLHA, folha, t, idx, [ler()]);
        for (altura = 0; altura < nivel.a; altura++) {
          irmao = ler();
          var par = (idx % 2 === 0) ? [no, irmao] : [irmao, no];
          idx >>= 1;
          no = m.H("fpai", 0, a8, T_FPAI, folha, t * 64 + altura, idx, par);
        }
        raizes.push(no);
      }
      var raiz = m.H("fraiz", 0, a8, T_FRAIZ, folha, 0, 0, raizes);
      var hl = BigInt(nivel.hl), mascara = (1n << hl) - 1n;
      for (var camada = 0; camada < nivel.d; camada++) {
        a8 = arv8(arvore);
        var passos = passosDe(raiz), pontas = [];
        for (i = 0; i < nivel.correntes; i++) pontas.push(m.andar(ler(), passos[i], A_W - 1 - passos[i], camada, a8, folha, i));
        no = m.H("ponta", camada, a8, T_PONTA, folha, 0, 0, pontas); idx = folha;
        for (altura = 0; altura < nivel.hl; altura++) {
          irmao = ler();
          var par2 = (idx % 2 === 0) ? [no, irmao] : [irmao, no];
          idx >>= 1;
          no = m.H("pai", camada, a8, T_PAI, altura, idx, 0, par2);
        }
        raiz = no;
        folha = Number(arvore & mascara); arvore >>= hl;
      }
      return pos === assinatura.length && hex(raiz) === hex(topo);
    } catch (e) { return false; }
  }

  var CHAVES_ABERTAS = {};      // semente (hex) -> ChaveCapsula: o topo custa para calcular

  // ---------------------------------------------------------------------------
  // BIP-39
  // ---------------------------------------------------------------------------

  // Mesma normalização do servidor: minúsculas, um espaço entre palavras.
  function normalizarFrase(frase) {
    return String(frase || "").normalize("NFKD").trim().toLowerCase().split(/\s+/).filter(Boolean).join(" ");
  }

  function validar(frase) {
    var palavras = normalizarFrase(frase).split(" ");
    if ([12, 15, 18, 21, 24].indexOf(palavras.length) < 0) return Promise.resolve(false);
    var bits = "";
    for (var i = 0; i < palavras.length; i++) {
      var idx = INDICE[palavras[i]];
      if (idx === undefined) return Promise.resolve(false);
      bits += ("00000000000" + idx.toString(2)).slice(-11);
    }
    var nCs = palavras.length * 11 / 33;
    var entropia = new Uint8Array((bits.length - nCs) / 8);
    for (var j = 0; j < entropia.length; j++) entropia[j] = parseInt(bits.substr(j * 8, 8), 2);
    return sha256(entropia).then(function (h) {
      var esperado = ("00000000" + h[0].toString(2)).slice(-8).slice(0, nCs);
      return esperado === bits.slice(-nCs);
    });
  }

  // 256 bits do gerador criptográfico do navegador = 24 palavras (8 bits de conferência).
  // Carteiras antigas de 12 palavras continuam entrando: validar() aceita 12 a 24.
  function gerar() {
    var entropia = raiz.crypto.getRandomValues(new Uint8Array(32));
    return sha256(entropia).then(function (h) {
      var bits = Array.prototype.map.call(entropia, function (b) {
        return ("00000000" + b.toString(2)).slice(-8);
      }).join("") + ("00000000" + h[0].toString(2)).slice(-8);
      var palavras = [];
      for (var i = 0; i < 24; i++) palavras.push(PALAVRAS[parseInt(bits.substr(i * 11, 11), 2)]);
      return palavras.join(" ");
    });
  }

  function seedDe(frase, senhaExtra) {
    var salt = te.encode("mnemonic" + String(senhaExtra || "").normalize("NFKD"));
    return sub.importKey("raw", te.encode(normalizarFrase(frase)), "PBKDF2", false, ["deriveBits"])
      .then(function (k) {
        return sub.deriveBits({ name: "PBKDF2", hash: "SHA-512", salt: salt, iterations: 2048 }, k, 512);
      })
      .then(function (b) { return new Uint8Array(b); });
  }

  // ---------------------------------------------------------------------------
  // Chaves e endereço
  // ---------------------------------------------------------------------------

  function enderecoDe(chavePublica) {
    return sha256(juntar("capsula_endereco_v3:", chavePublica)).then(function (h) {
      var x = hex(h);
      return { endereco: "CAPS" + x.slice(0, 40), fingerprint: x.slice(0, 8) };
    });
  }

  function conferirAssinatura(chavePublicaHex, dados, assinaturaHex) {
    return Promise.resolve().then(function () {
      return conferirDono(deHex(chavePublicaHex), dados, deHex(assinaturaHex));
    }).catch(function () { return false; });
  }

  // ---------------------------------------------------------------------------
  // Mensagens assinadas (mesmos formatos do Python)
  // ---------------------------------------------------------------------------

  function mensagemRequisicao(metodo, caminho, ts, nonce, hashCorpo) {
    return te.encode(["capsula-req-v1", metodo.toUpperCase(), caminho, ts, nonce, hashCorpo].join("\n"));
  }
  // Transação de dinheiro (igual a consenso/autorizacao.mensagem_tx). O nó de
  // entrada escreve o evento, mas o débito exato é assinado AQUI: sem isto ele
  // poderia pegar um pedido de 1 CEDU e escrever 1000 para o endereço dele.
  var VALOR_MAX = Number.MAX_SAFE_INTEGER;
  function mensagemTx(de, nonce, para, valor, token) {
    if (!Number.isSafeInteger(valor) || valor <= 0 || valor > VALOR_MAX) throw new Error("valor da transação inválido");
    if (!para || String(para).indexOf("\n") >= 0) throw new Error("destino da transação inválido");
    return te.encode(["capsula-tx-v1", de, nonce, String(para), String(valor), String(token || "CEDUCOIN")].join("\n"));
  }
  // 1 CEDU = 1e8 micro-unidades (inteiros: nada de soma de float na chain)
  function paraMicro(valor) {
    return Math.round(Number(valor) * 100000000);
  }

  function mensagemCartao(endereco, epoca, publica) {
    return te.encode("capsula-chat-chave-v2\n" + endereco + "\n" + epoca + "\n" + publica.toLowerCase());
  }
  function mensagemRemetente(de, para, ts, cifrado) {
    return te.encode(["capsula-chat-msg-v2", de, para, ts, String(cifrado.epoca), String(cifrado.token).toLowerCase(),
      String(cifrado.nonce).toLowerCase(), String(cifrado.ciphertext).toLowerCase()].join("\n"));
  }

  // Assinatura de documento (igual a crypto/assinatura_documento.py). Os campos
  // têm formato fixo: um nó não consegue fazer passar por "documento" uma
  // mensagem que na verdade seria uma requisição de transferência.
  var HEX64 = /^[0-9a-f]{64}$/;
  var PAPEL = /^[a-z][a-z0-9_-]{0,39}$/;
  function mensagemDocumento(doc) {
    var bid = doc && doc.bid;
    if (!HEX64.test(String(doc.merkle_root || ""))) throw new Error("merkle_root do documento inválido");
    if (!HEX64.test(String(doc.file_hash || ""))) throw new Error("file_hash do documento inválido");
    if (!PAPEL.test(String(doc.papel || ""))) throw new Error("papel inválido");
    if (!/^[0-9a-f]{8}$/.test(String(doc.dono_fingerprint || ""))) throw new Error("dono do documento inválido");
    if (!Number.isSafeInteger(bid) || bid < 0) throw new Error("número do documento inválido");
    return te.encode(["capsula-doc-v1", doc.merkle_root, doc.file_hash, doc.papel, doc.dono_fingerprint, String(bid)].join("\n"));
  }

  // Confere, AQUI, uma assinatura gravada no manifesto de um documento.
  function assinaturaDocumentoValida(entrada, doc) {
    if (!entrada || entrada.formato !== "capsula-doc-v1") return Promise.resolve(false);
    var dados, chave;
    try {
      dados = mensagemDocumento({ merkle_root: doc.merkle_root, file_hash: doc.file_hash, papel: entrada.role,
                                  dono_fingerprint: doc.dono_fingerprint, bid: doc.bid });
      chave = deHex(String(entrada.public_key || ""));
    } catch (e) { return Promise.resolve(false); }
    if (chave.length !== 32) return Promise.resolve(false);
    return enderecoDe(chave).then(function (e) {
      if (e.endereco !== entrada.address || e.fingerprint !== entrada.fingerprint) return false;
      return conferirAssinatura(entrada.public_key, dados, String(entrada.signature || ""));
    });
  }

  // O cartão de chat é do endereço que diz ser? (evita que um nó troque a chave)
  // A chave de trancar muda a cada época; é a assinatura do endereço que amarra cada uma ao dono.
  function cartaoValido(cartao) {
    if (!cartao || !epocaValida(cartao.epoca) || typeof cartao.pubkey !== "string"
        || cartao.pubkey.length !== 2 * T_PUBLICA) return Promise.resolve(false);
    var chave;
    try {
      chave = deHex(cartao.chave);
      if (!trancaPublicaValida(deHex(cartao.pubkey))) return Promise.resolve(false);
    } catch (e) { return Promise.resolve(false); }
    if (chave.length !== 32) return Promise.resolve(false);
    return enderecoDe(chave).then(function (e) {
      if (e.endereco !== cartao.address) return false;
      return conferirAssinatura(cartao.chave, mensagemCartao(cartao.address, cartao.epoca, cartao.pubkey), cartao.assinatura);
    });
  }

  // A mensagem foi mesmo assinada por quem aparece como remetente?
  function remetenteValido(de, para, ts, cifrado) {
    var rem = (cifrado && cifrado.remetente) || {};
    var chave;
    try { chave = deHex(String(rem.chave || "")); } catch (e) { return Promise.resolve(false); }
    if (chave.length !== 32) return Promise.resolve(false);
    return enderecoDe(chave).then(function (e) {
      if (e.endereco !== de) return false;
      return conferirAssinatura(rem.chave, mensagemRemetente(de, para, ts, cifrado), String(rem.assinatura || ""));
    });
  }

  // ---------------------------------------------------------------------------
  // Chave de trancar da Capsula (nível 640, sem blocos): mesma conta, byte a byte,
  // de crypto/capsula_tranca.py e do estudo público (capsula-key). Formato em
  // capsula/TRANCA.md; respostas certas em tests/vetores_tranca.json.
  // ESTUDO: sem revisão de especialista; a conta não é de tempo constante.
  // ---------------------------------------------------------------------------

  // SHAKE-256 com saída de qualquer tamanho (a assinatura usa a versão curta, lá em cima)
  function shakeLongo(m, saida) {
    var s = KS, k, pos = 0, n = m.length, TAXA = 136;
    s.fill(0);
    while (n - pos >= TAXA) {
      for (k = 0; k < TAXA; k++) s[k >> 2] ^= m[pos + k] << (8 * (k & 3));
      keccakF(s); pos += TAXA;
    }
    for (k = 0; pos + k < n; k++) s[k >> 2] ^= m[pos + k] << (8 * (k & 3));
    s[k >> 2] ^= 0x1f << (8 * (k & 3));
    s[(TAXA - 1) >> 2] ^= 0x80 << (8 * ((TAXA - 1) & 3));
    var out = new Uint8Array(saida), i = 0, j;
    while (i < saida) {
      keccakF(s);
      for (j = 0; j < TAXA && i < saida; j++, i++) out[i] = (s[j >> 2] >>> (8 * (j & 3))) & 0xff;
    }
    return out;
  }

  var T_N = 640, T_NB = 8, T_Q = 32768, T_LEN = 16;
  var T_PUBLICA = 2 * T_N * T_NB;                    // 10.240 bytes
  var T_PACOTE = 2 * (T_NB * T_N + T_NB * T_NB);     // 10.368 bytes
  var T_RUIDO = [4643, 13363, 20579, 25843, 29227, 31145, 32103, 32525, 32688, 32744, 32761, 32766];
  var T_MAPA = new Uint8Array(100);                  // o Mapa dos 9 Reinos, 10 x 10
  (function () {
    for (var i = 0; i < 10; i++) for (var j = 0; j < 10; j++) T_MAPA[10 * i + j] = (i * j) % 9 === 0 ? 9 : (i * j) % 9;
  })();

  // SHAKE-256 das partes separadas por "|"
  function HT(partes, n) {
    var bytes = partes.map(function (x) { return typeof x === "string" ? te.encode(x) : x; });
    var total = bytes.length - 1, i, pos = 0;
    for (i = 0; i < bytes.length; i++) total += bytes[i].length;
    var m = new Uint8Array(total);
    for (i = 0; i < bytes.length; i++) { if (i) m[pos++] = 124; m.set(bytes[i], pos); pos += bytes[i].length; }
    return shakeLongo(m, n);
  }
  function deU16(b) {
    var r = new Int32Array(b.length / 2);
    for (var i = 0; i < r.length; i++) r[i] = (b[2 * i] << 8) | b[2 * i + 1];
    return r;
  }
  function emU16(M) {
    var r = new Uint8Array(2 * M.length);
    for (var i = 0; i < M.length; i++) { r[2 * i] = M[i] >> 8; r[2 * i + 1] = M[i] & 255; }
    return r;
  }

  // A tabela pública A (640 x 640), igual para todos: sai do Mapa pelo SHAKE-256
  var _tabelaTranca = null;
  function tabelaTranca() {
    if (!_tabelaTranca) {
      var A = deU16(shakeLongo(juntar("capsula-ref-640", T_MAPA), 2 * T_N * T_N));
      for (var i = 0; i < A.length; i++) A[i] &= T_Q - 1;
      _tabelaTranca = A;
    }
    return _tabelaTranca;
  }
  // n números pequenos (de -12 a 12), tirados do SHAKE-256 pela tabela T_RUIDO
  function ruidoTranca(etiqueta, semente, n) {
    var r = deU16(HT([etiqueta, semente], 2 * n)), e = new Int32Array(n);
    for (var i = 0; i < n; i++) {
      var t = r[i] >> 1, tam = 0;
      for (var k = 0; k < T_RUIDO.length; k++) if (t > T_RUIDO[k]) tam++;
      e[i] = (r[i] & 1) ? -tam : tam;
    }
    return e;
  }
  // Da semente (32 bytes): a matriz privada S (640 x 8, de zeros e uns) e a pública B = A·S + ruído
  function trancaDaSemente(semente) {
    if (semente.length !== 32) throw new Error("a semente tem 32 bytes");
    var A = tabelaTranca(), sb = HT(["matriz", semente], T_N * T_NB / 8), S = new Uint8Array(T_N * T_NB), i, j, k;
    for (i = 0; i < T_N * T_NB; i++) S[i] = (sb[i >> 3] >> (7 - (i & 7))) & 1;
    var B = ruidoTranca("e", semente, T_N * T_NB);
    for (i = 0; i < T_N; i++) for (k = 0; k < T_N; k++) {
      var a = A[i * T_N + k];
      for (j = 0; j < T_NB; j++) if (S[k * T_NB + j]) B[i * T_NB + j] += a;
    }
    for (i = 0; i < B.length; i++) B[i] &= T_Q - 1;
    return { S: S, recusa: HT(["recusa", semente], T_LEN), publica: emU16(B) };
  }
  function trancaPublicaValida(publica) {
    if (!publica || publica.length !== T_PUBLICA) return false;
    for (var i = 0; i < T_PUBLICA; i += 2) if (publica[i] & 0x80) return false;
    return true;
  }
  function trancaDigital(publica) { return HT(["digital", publica], 32); }
  function trancaMonta(publica, mu) {
    var A = tabelaTranca(), B = deU16(publica);
    var g = HT(["g", trancaDigital(publica), mu], 32 + T_LEN), sem = g.subarray(0, 32), k = g.slice(32);
    var S1 = ruidoTranca("s1", sem, T_NB * T_N), C1 = ruidoTranca("e1", sem, T_NB * T_N),
        C2 = ruidoTranca("e2", sem, T_NB * T_NB), i, j, x;
    for (i = 0; i < T_NB; i++) for (x = 0; x < T_N; x++) {
      var s = S1[i * T_N + x]; if (!s) continue;
      for (j = 0; j < T_N; j++) C1[i * T_N + j] += s * A[x * T_N + j];
      for (j = 0; j < T_NB; j++) C2[i * T_NB + j] += s * B[x * T_NB + j];
    }
    for (i = 0; i < T_NB * T_NB; i++) C2[i] += ((mu[15 - (i >> 2)] >> (2 * (i & 3))) & 3) * (T_Q >> 2);
    for (i = 0; i < C1.length; i++) C1[i] &= T_Q - 1;
    for (i = 0; i < C2.length; i++) C2[i] &= T_Q - 1;
    return { c: juntar(emU16(C1), emU16(C2)), k: k };
  }
  // Tranca para uma chave pública: { segredo (16 bytes), pacote (10.368 bytes) }.
  // `mu` são os 16 bytes sorteados; só os testes passam um valor fixo.
  function trancaTranca(publica, mu) {
    if (!trancaPublicaValida(publica)) throw new Error("chave pública de trancar inválida");
    mu = mu || raiz.crypto.getRandomValues(new Uint8Array(T_LEN));
    if (mu.length !== T_LEN) throw new Error("mu tem 16 bytes");
    var r = trancaMonta(publica, mu);
    return { segredo: HT(["ss", r.c, r.k], T_LEN), pacote: r.c };
  }
  // Abre um pacote. Se o pacote foi mexido, sai um segredo que não serve para nada.
  function trancaAbre(chave, pacote) {
    if (pacote.length !== T_PACOTE) throw new Error("pacote de tamanho errado");
    var v = deU16(pacote), C1 = v.subarray(0, T_NB * T_N), C2 = v.subarray(T_NB * T_N), mu = new Uint8Array(T_LEN), i, j, x;
    for (i = 0; i < T_NB; i++) for (j = 0; j < T_NB; j++) {
      var acc = C2[i * T_NB + j];
      for (x = 0; x < T_N; x++) if (chave.S[x * T_NB + j]) acc -= C1[i * T_N + x];
      var m = (((acc & (T_Q - 1)) + (T_Q >> 3)) >> 13) & 3, n = i * T_NB + j;
      mu[15 - (n >> 2)] |= m << (2 * (n & 3));
    }
    var r = trancaMonta(chave.publica, mu), igual = 1;
    for (i = 0; i < pacote.length; i++) if (r.c[i] !== pacote[i]) igual = 0;
    return HT(["ss", pacote, igual ? r.k : chave.recusa], T_LEN);
  }

  // Épocas: a matriz muda a cada 7 dias, a semente (as 24 palavras) não.
  var SEGUNDOS_DA_EPOCA = 7 * 24 * 3600, EPOCA_MAXIMA = 2147483647;
  function epocaValida(t) { return Number.isInteger(t) && t >= 0 && t <= EPOCA_MAXIMA; }
  function epocaDe(unix) { return Math.floor(unix / SEGUNDOS_DA_EPOCA); }
  function epocaAtual() { return epocaDe(Math.floor(Date.now() / 1000)); }
  function sementeDaEpoca(semente, t) {
    if (!epocaValida(t)) throw new Error("época inválida");
    return HT(["epoca", semente, String(t)], 32);
  }

  // ---------------------------------------------------------------------------
  // Chat: chave de trancar da Capsula + HKDF-SHA256 + AES-256-GCM
  // (igual a crypto/chat_crypto.py)
  // ---------------------------------------------------------------------------

  function chaveAes(segredo) {
    return sub.importKey("raw", segredo, "HKDF", false, ["deriveBits"])
      .then(function (k) {
        // salt de zeros = o que o HKDF do Python usa quando salt=None (RFC 5869)
        return sub.deriveBits({ name: "HKDF", hash: "SHA-256", salt: new Uint8Array(32),
          info: te.encode("CAPSULA_CHAT_AES_v2") }, k, 256);
      })
      .then(function (bits) { return sub.importKey("raw", bits, "AES-GCM", false, ["encrypt", "decrypt"]); });
  }

  // ---------------------------------------------------------------------------
  // Tríade de árvores: três pontas de um triângulo, uma árvore em cada lado e o
  // centro como número público. Mesma conta, byte a byte, de crypto/triade.py;
  // formato em capsula/TRIADE.md. A carteira usa o modo "lados".
  // ESTUDO: é a estrutura da carteira; não deixa a assinatura de baixo mais forte.
  // ---------------------------------------------------------------------------

  var TR_VERSAO = 1, TR_PONTAS = 1, TR_LADOS = 2, TR_PARES = [[0, 1], [1, 2], [2, 0]], TR_SEM_RAMO = 0xff, TR_N = 32;

  function TM(rotulo, partes, n) { return shake256(juntar.apply(null, [rot(rotulo)].concat(partes)), undefined, n || TR_N); }
  function medido(d) { return juntar(be32(d.length), d); }
  function trSegredo(ident, v, ponta) { return TM("triade-ponta", [ident, [v], medido(ponta), new Uint8Array(TR_N)]); }
  function trSementeDoLado(ident, r, k) { return TM("triade-lado", [ident, [r], k[TR_PARES[r][0]], k[TR_PARES[r][1]]]); }
  function trCompromisso(ident, r, pub) { return TM("triade-ramo", [ident, [r], pub]); }
  function trCentro(modo, nivel, temFrase, ident, c) {
    return TM("triade-centro", [[modo], nivel.cabecalho, [temFrase], ident, c[0], c[1], c[2]]);
  }
  function trMensagem(modo, ramo, ident, centro, dados) {
    return juntar(rot("triade-msg"), [TR_VERSAO, modo, ramo], ident, centro, dados);
  }

  // Das 24 palavras às três pontas (ver "Das 24 palavras às três pontas" em TRIADE.md)
  function trPontasDaBase(base) { return [0, 1, 2].map(function (v) { return TM("triade-origem", [base, [v]]); }); }
  function trIdentDasPontas(pontas) { return TM("triade-ident", pontas.map(medido)); }

  // A tríade inteira: a parte pública (ident, marcas e centro) e a chave de cada lado.
  function triadeCompleta(pontas) {
    if (pontas.length !== 3 || new Set(pontas.map(hex)).size !== 3) throw new Error("São três pontas diferentes.");
    var ident = trIdentDasPontas(pontas);
    var k = pontas.map(function (p, v) { return trSegredo(ident, v, p); });
    var chaves = [0, 1, 2].map(function (r) { return chaveAberta(trSementeDoLado(ident, r, k)); });
    var c = chaves.map(function (ch, r) { return trCompromisso(ident, r, ch.publica); });
    var f = { modo: TR_LADOS, nivel: NIVEL_PADRAO, ident: ident, c: c };
    f.centro = trCentro(TR_LADOS, NIVEL_PADRAO, 0, ident, c);
    return { ficha: f, chaves: chaves };
  }

  // Quem assina por um lado: no campo da chave vai o centro; a assinatura leva o que
  // falta para qualquer um refazer o centro (ident, chave do lado e as marcas dos outros dois).
  function assinanteDoLado(f, r, chave) {
    var outros = [0, 1, 2].filter(function (x) { return x !== r; }).map(function (x) { return f.c[x]; });
    return {
      publica: f.centro,
      assinar: function (dados) {
        return chave.assinarAosPoucos(trMensagem(TR_LADOS, r, f.ident, f.centro, dados)).then(function (s) {
          return juntar([TR_VERSAO, TR_LADOS, r, 0], f.ident, chave.publica, outros[0], outros[1], s);
        });
      },
    };
  }

  function conferirTriade(centro, dados, s) {
    try {
      if (centro.length !== TR_N || s.length < 4 + 4 * TR_N + 5) return false;
      var modo = s[1], ramo = s[2], temFrase = s[3];
      if (s[0] !== TR_VERSAO || (temFrase !== 0 && temFrase !== 1)) return false;
      var ident = s.slice(4, 4 + TR_N), resto = s.slice(4 + TR_N), nivel, c, sig;
      if (modo === TR_LADOS) {
        if (ramo !== 0 && ramo !== 1 && ramo !== 2) return false;
        var pub = resto.slice(0, TR_N);
        sig = resto.slice(3 * TR_N);
        nivel = nivelDoCabecalho(sig);
        if (!nivel || sig.length !== nivel.tamanho) return false;
        c = [resto.slice(TR_N, 2 * TR_N), resto.slice(2 * TR_N, 3 * TR_N)];
        c.splice(ramo, 0, trCompromisso(ident, ramo, pub));
        if (hex(trCentro(modo, nivel, temFrase, ident, c)) !== hex(centro)) return false;
        return conferirCapsula(pub, trMensagem(TR_LADOS, ramo, ident, centro, dados), sig);
      }
      if (modo === TR_PONTAS) {
        if (ramo !== TR_SEM_RAMO) return false;
        var pubs = [0, 1, 2].map(function (r) { return resto.slice(r * TR_N, (r + 1) * TR_N); });
        sig = resto.slice(3 * TR_N);
        nivel = nivelDoCabecalho(sig);
        if (!nivel || sig.length !== 3 * nivel.tamanho) return false;
        c = pubs.map(function (p, r) { return trCompromisso(ident, r, p); });
        if (hex(trCentro(modo, nivel, temFrase, ident, c)) !== hex(centro)) return false;
        var t = nivel.tamanho;
        return [0, 1, 2].every(function (r) {
          return conferirCapsula(pubs[r], trMensagem(TR_PONTAS, r, ident, centro, dados), sig.slice(r * t, (r + 1) * t));
        });
      }
      return false;
    } catch (e) { return false; }
  }

  // Assinatura de dono de endereço: comum ou de tríade, separadas pelo primeiro byte
  // (igual a crypto/assinatura_dono.py).
  function conferirDono(chave, dados, assinatura) {
    return assinatura.length > 0 && assinatura[0] === TR_VERSAO
      ? conferirTriade(chave, dados, assinatura) : conferirCapsula(chave, dados, assinatura);
  }

  // ---------------------------------------------------------------------------
  // Carteira aberta
  // ---------------------------------------------------------------------------

  function seedValidada(frase, senhaExtra) {
    return validar(frase).then(function (ok) {
      if (!ok) throw new Error("Seed inválida: confira as palavras (a última palavra tem um código de conferência).");
      return seedDe(frase, senhaExtra);
    });
  }

  function chaveAberta(semente) {
    var h = hex(semente);
    if (!CHAVES_ABERTAS[h]) CHAVES_ABERTAS[h] = new ChaveCapsula(semente);
    return CHAVES_ABERTAS[h];
  }

  // A carteira comum: uma árvore só, nascida direto das 24 palavras. É o endereço
  // das carteiras criadas antes da tríade; continua aceito pela rede.
  function abrirComum(frase, senhaExtra) {
    return seedValidada(frase, senhaExtra).then(function (seed) {
      return Promise.all([sha256(juntar("capsula_auth_v1:", seed)), sha256(juntar("capsula_tranca_v1:", seed))]);
    }).then(function (sementes) {
      var chave = chaveAberta(sementes[0]);
      return montarCarteira({ publica: chave.publica, assinar: function (b) { return chave.assinarAosPoucos(b); } },
                            sementes[1], { tipo: "comum" });
    });
  }

  // A carteira em tríade: das 24 palavras saem as três pontas, das pontas os três
  // lados (uma árvore em cada), e dos lados o centro, que é a chave pública e dá o
  // endereço. Assina com o lado 0 (pontas 1 e 2); os outros dois entram como marcas.
  function triadeDaSeed(seed) {
    return sha256(juntar("capsula_triade_v1:", seed)).then(function (base) {
      var t = triadeCompleta(trPontasDaBase(base));
      return assinanteDoLado(t.ficha, 0, t.chaves[0]);
    });
  }
  function abrirTriade(frase, senhaExtra) {
    return seedValidada(frase, senhaExtra).then(function (seed) {
      return Promise.all([triadeDaSeed(seed), sha256(juntar("capsula_tranca_v1:", seed))]);
    }).then(function (r) { return montarCarteira(r[0], r[1], { tipo: "triade" }); });
  }

  // `assinante` = { publica: 32 bytes que vão no campo da chave, assinar(bytes) -> Promise<assinatura> }
  function montarCarteira(assinante, sementeDoChat, extra) {
      return enderecoDe(assinante.publica).then(function (id) {
        var chavePublica = hex(assinante.publica);

        // A matriz de cada época sai da semente na hora; guarda só as últimas usadas.
        var chavesDeEpoca = {};
        function chaveDaEpoca(t) {
          if (!sementeDoChat) throw new Error("As mensagens desta carteira abrem só com as 24 palavras mestras.");
          if (!chavesDeEpoca[t]) {
            if (Object.keys(chavesDeEpoca).length >= 8) chavesDeEpoca = {};
            chavesDeEpoca[t] = trancaDaSemente(sementeDaEpoca(sementeDoChat, t));
          }
          return chavesDeEpoca[t];
        }

        // Assinatura sem contador: nada para guardar entre uma e outra. Leva 1 a 2
        // segundos; por isso é feita aos poucos, sem travar a tela.
        function assinarBytes(bytes) { return assinante.assinar(bytes); }
        function assinar(bytes) { return assinarBytes(bytes).then(hex); }

        var carteira = {
          endereco: id.endereco,
          fingerprint: id.fingerprint,
          chavePublica: chavePublica,
          // chave pública de trancar desta carteira numa época (hex)
          chatPublicaDaEpoca: function (t) { return hex(chaveDaEpoca(t).publica); },

          // Uma requisição assinada (ver auth/requisicao_assinada.py). Devolve
          // { cabecalhos, corpo }: a assinatura tem dezenas de KB e não cabe em
          // cabeçalho, então vai NA FRENTE do corpo:
          //   [4 bytes: tamanho][assinatura do pedido][4 bytes: tamanho][assinatura da transação][corpo de verdade]
          // `tx` (opcional) = { para, valor, token }: o débito que esta requisição
          // pode causar, assinado à parte e preso a este mesmo nonce.
          pedido: function (metodo, caminho, corpo, tx) {
            corpo = corpo || new Uint8Array(0);
            var ts = String(Math.floor(Date.now() / 1000));
            var nonce = hex(raiz.crypto.getRandomValues(new Uint8Array(16)));
            var dadosTx = null;
            if (tx) dadosTx = mensagemTx(id.endereco, nonce, tx.para, tx.valor, tx.token);
            return sha256(corpo).then(function (h) {
              return assinarBytes(mensagemRequisicao(metodo, caminho, ts, nonce, hex(h))).then(function (a) {
                return (dadosTx ? assinarBytes(dadosTx) : Promise.resolve(new Uint8Array(0))).then(function (b) { return [a, b]; });
              });
            }).then(function (a) {
              var cab = { "X-Capsula-Chave": chavePublica, "X-Capsula-Ts": ts,
                          "X-Capsula-Nonce": nonce, "X-Capsula-Assinatura": "corpo" };
              if (tx) cab["X-Capsula-Tx"] = JSON.stringify({
                para: String(tx.para), valor: tx.valor, token: String(tx.token || "CEDUCOIN") });
              return { cabecalhos: cab, corpo: juntar(be32(a[0].length), a[0], be32(a[1].length), a[1], corpo) };
            });
          },

          // Assina um documento: { merkle_root, file_hash, papel, dono_fingerprint, bid }
          assinarDocumento: function (doc) {
            var dados;
            try { dados = mensagemDocumento(doc); } catch (e) { return Promise.reject(e); }
            return assinar(dados);
          },

          // Confirma que as mensagens foram entregues, para os nós poderem apagar.
          // Igual a crypto/chat_provas.py (mensagem_confirmacao): ids únicos e
          // ordenados, e só ids em hex — nada que possa virar outra mensagem.
          assinarConfirmacaoChat: function (ids) {
            var lista = Array.from(new Set(ids || [])).sort();
            if (!lista.length || lista.length > 500 || !lista.every(function (i) { return /^[0-9a-f]{16,64}$/.test(i); }))
              return Promise.reject(new Error("ids de mensagem inválidos"));
            var ts = String(Math.floor(Date.now() / 1000));
            var dados = te.encode(["capsula-chat-ack-v1", id.endereco, ts, lista.join(",")].join("\n"));
            return assinar(dados).then(function (a) {
              return { ids: lista, prova: { chave: chavePublica, ts: ts, assinatura: a } };
            });
          },

          // Responde ao desafio do WebSocket do chat (igual a chat_provas.ws_valido).
          // Só aceita um desafio de 64 hex: o nó não consegue usar esta função para
          // obter a assinatura de outra coisa.
          assinarDesafioChat: function (desafio) {
            if (!/^[0-9a-f]{64}$/.test(String(desafio || ""))) return Promise.reject(new Error("desafio inválido"));
            var dados = te.encode(["capsula-chat-ws-v1", id.endereco, desafio].join("\n"));
            return assinar(dados).then(function (a) {
              return { type: "auth", chave: chavePublica, assinatura: a };
            });
          },

          // O cartão da época de agora (ou da época pedida): chave de trancar + prova do dono.
          cartaoChat: function (epoca) {
            var t = epoca === undefined ? epocaAtual() : epoca, publica;
            try { publica = hex(chaveDaEpoca(t).publica); } catch (e) { return Promise.reject(e); }
            return assinar(mensagemCartao(id.endereco, t, publica)).then(function (a) {
              return { address: id.endereco, epoca: t, pubkey: publica, chave: chavePublica, assinatura: a };
            });
          },

          // Cifra para o dono do cartão — só depois de conferir que o cartão é dele.
          cifrarPara: function (cartao, texto) {
            var para = cartao && cartao.address;
            return cartaoValido(cartao).then(function (ok) {
              if (!ok) throw new Error("A chave de chat de " + para + " não tem prova válida do dono. Mensagem não enviada.");
              if (cartao.epoca > epocaAtual() + 1) throw new Error("A chave de chat de " + para + " é de uma época que ainda não chegou. Mensagem não enviada.");
              return trancaTranca(deHex(cartao.pubkey));
            }).then(function (r) {
              var nonce = raiz.crypto.getRandomValues(new Uint8Array(12));
              return chaveAes(r.segredo).then(function (aes) {
                return sub.encrypt({ name: "AES-GCM", iv: nonce }, aes, te.encode(texto));
              }).then(function (ct) {
                var cifrado = { epoca: cartao.epoca, token: hex(r.pacote), nonce: hex(nonce), ciphertext: hex(ct) };
                var ts = new Date().toISOString();
                return assinar(mensagemRemetente(id.endereco, para, ts, cifrado)).then(function (a) {
                  cifrado.remetente = { chave: chavePublica, assinatura: a };
                  return { timestamp: ts, encrypted: cifrado };
                });
              });
            });
          },

          // Abre uma mensagem da caixa de entrada e confere o remetente aqui mesmo:
          // o "verificado" que o nó manda não conta, quem decide é o navegador.
          decifrar: function (msg) {
            var enc = msg.encrypted || {};
            return Promise.resolve()
              .then(function () { return trancaAbre(chaveDaEpoca(enc.epoca), deHex(String(enc.token || ""))); })
              .then(chaveAes)
              .then(function (aes) {
                return sub.decrypt({ name: "AES-GCM", iv: deHex(enc.nonce) }, aes, deHex(enc.ciphertext));
              })
              .then(function (claro) {
                return remetenteValido(msg.from_address, id.endereco, msg.timestamp, enc).then(function (v) {
                  return { texto: new TextDecoder().decode(claro), verificado: v };
                });
              });
          },
        };
        Object.keys(extra || {}).forEach(function (k) { carteira[k] = extra[k]; });
        return Object.freeze(carteira);
      });
  }

  // fetch com a requisição assinada. Assina os BYTES que vão de fato no corpo,
  // inclusive de formulários com arquivo (monta o multipart antes de assinar).
  // `init.tx` = { para, valor, token } assina também o débito (ver mensagemTx).
  function fetchAssinado(carteira, url, init) {
    init = Object.assign({}, init || {});
    var metodo = (init.method || "GET").toUpperCase();
    var u = new URL(url);
    var caminho = u.pathname + u.search;
    var headers = new Headers(init.headers || {});

    var corpoPronto;
    if (init.body === undefined || init.body === null) {
      corpoPronto = Promise.resolve(new Uint8Array(0));
    } else if (typeof init.body === "string") {
      corpoPronto = Promise.resolve(te.encode(init.body));
    } else {
      var req = new Request(url, { method: metodo, body: init.body });
      var tipo = req.headers.get("content-type");
      if (tipo && !headers.has("content-type")) headers.set("content-type", tipo);
      corpoPronto = req.arrayBuffer().then(function (b) { return new Uint8Array(b); });
    }

    return corpoPronto.then(function (corpo) {
      return carteira.pedido(metodo, caminho, corpo, init.tx).then(function (p) {
        Object.keys(p.cabecalhos).forEach(function (k) { headers.set(k, p.cabecalhos[k]); });
        // a assinatura viaja no corpo: pedido que não teria corpo vai como POST e
        // diz o método de verdade (é o método de verdade que está assinado)
        if (metodo !== "POST" && metodo !== "PUT" && metodo !== "PATCH") {
          headers.set("X-Capsula-Metodo", metodo);
          init.method = "POST";
        }
        init.headers = headers;
        init.body = p.corpo;
        delete init.tx;
        return raiz.fetch(url, init);
      });
    });
  }

  raiz.CapsulaChaves = Object.freeze({
    validar: validar, gerar: gerar, fetchAssinado: fetchAssinado,
    // abrir = a carteira em tríade (o endereço sai do centro). abrirComum = a carteira de
    // antes da tríade, com as mesmas palavras: serve para trazer o saldo do endereço antigo.
    abrir: abrirTriade, abrirComum: abrirComum,
    cartaoValido: cartaoValido, remetenteValido: remetenteValido, paraMicro: paraMicro,
    epocaAtual: epocaAtual,
    assinaturaDocumentoValida: assinaturaDocumentoValida,
    sha256Hex: function (bytes) { return sha256(bytes).then(hex); },
    enderecoDe: function (h) {
      return enderecoDe(deHex(h));
    },
    conferirAssinatura: conferirAssinatura,
    _interno: { seedDe: seedDe, normalizarFrase: normalizarFrase, mensagemRequisicao: mensagemRequisicao,
                mensagemTx: mensagemTx, shake256: shake256, shakeLongo: shakeLongo, NIVEIS: NIVEIS, NIVEL_PADRAO: NIVEL_PADRAO,
                tranca: { daSemente: trancaDaSemente, tranca: trancaTranca, abre: trancaAbre, digital: trancaDigital,
                          sementeDaEpoca: sementeDaEpoca, epocaDe: epocaDe, epocaAtual: epocaAtual },
                ChaveCapsula: ChaveCapsula, conferirCapsula: conferirCapsula, conferirTriade: conferirTriade, triadeDaSeed: triadeDaSeed },
  });
})(typeof globalThis !== "undefined" ? globalThis : window);
