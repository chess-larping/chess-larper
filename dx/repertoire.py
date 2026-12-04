"""My Openings: your repertoire, how your games go in it, and courses to learn it.

COURSES holds the lessons. Every chapter is a full line from move 1: (san, note, arrows).
Arrows are "from+to:colour" (g what the move does, b control/defence, r threat/target, y plan).
`key` is how many plies of a chapter's line a game must follow to count as "this chapter".
validate_repertoire.py checks every move with python-chess and every move of yours with Stockfish.

`personal(user)` reads your chess.com games: which openings you play, your score in each, and, per chapter,
where you left the line yourself (the moves to fix).
"""
import collections
import io
import re

import chess
import chess.pgn

import chesscom

COURSES = [
    # ================================================================== WHITE: your Scotch
    {
        "id": "scotch", "name": "Your 1.e4: the Scotch", "side": "w", "kind": "yours",
        "tagline": "1.e4 e5 2.Nf3 Nc6 3.d4, plus what to do when they avoid it (2...Nf6, 2...d5, 1...d5).",
        "idea": "Open the centre on move 3 before Black is ready. Your pieces come out fast, the d4 knight or queen sits in the middle, "
                "and Black's usual counterplay against e4 and f2 is slower than in other e4 e5 openings.",
        "plans": ["Pieces to natural squares: Nc3, Be3 or Bg5, Bd3 or Bc4", "Castle (often queenside after Qxd4) and push e5/f4",
                  "Hit loose bishops and knights with gain of time"],
        "chapters": [
            {"id": "qxd4", "name": "4...Nxd4 5.Qxd4: the queen in the centre", "key": 8, "moves": [
                ("e4", "Takes the centre and frees the queen and the f1 bishop.", "e4d5:b e4f5:b"),
                ("e5", "Black claims the same space.", ""),
                ("Nf3", "Develops with an attack on e5.", "f3e5:r"),
                ("Nc6", "Defends e5 with a piece.", "c6e5:b"),
                ("d4", "The Scotch. You open the centre now, while Black's pieces are still at home.", "d4e5:r"),
                ("exd4", "Black has to take, otherwise d5 or dxe5 gains space or a pawn.", ""),
                ("Nxd4", "Recapture with the knight. It is centralised and eyes c6, e6, f5 and b5.", "d4c6:b d4f5:b"),
                ("Nxd4", "The most common answer in your games: trade knights to pull your queen forward.", ""),
                ("Qxd4", "A queen on d4 is strong here: Black has no knight left to chase it with, so it will cost Black time (…c5 or …Ne7-c6).",
                 "d4g7:r d4a7:r"),
                ("d6", "Solid: supports a later …c5 and opens the c8 bishop.", "c8g4:y"),
                ("Nc3", "Develop and protect e4. Ignore small threats; just get your pieces out.", "c3e4:b c3d5:b"),
                ("Nf6", "Black develops and hits e4.", "f6e4:r"),
                ("Bg5", "Pins the knight to nothing yet, but it adds pressure on f6 and prepares queenside castling.", "g5f6:r"),
                ("Be7", "Breaks the pin and prepares to castle.", ""),
                ("O-O-O", "Opposite-side castling: your rook lands on the d-file at once, and your kingside pawns are free to attack.",
                 "d1d6:r f2f4:y"),
                ("O-O", "Black castles too.", ""),
                ("e5", "Hit the f6 knight and open the d-file toward d6. This is why the queen on d4 and the rook on d1 work together.",
                 "e5f6:r e5d6:r d1d6:r"),
            ]},
            {"id": "bc5trap", "name": "5...Bc5?? after 5.Qxd4: free bishop", "key": 10, "moves": [
                ("e4", "", ""), ("e5", "", ""), ("Nf3", "", ""), ("Nc6", "", ""), ("d4", "", ""), ("exd4", "", ""),
                ("Nxd4", "", ""), ("Nxd4", "", ""), ("Qxd4", "Your queen sits in the centre.", ""),
                ("Bc5", "A natural-looking attack on your queen, and a blunder: nothing defends c5.", "c5d4:r"),
                ("Qxc5", "Just take it. Before you move your queen away from an attack, always check whether you can take the attacker.", ""),
                ("Nf6", "", ""),
                ("Nc3", "A piece up. Develop, castle and trade pieces.", ""),
            ]},
            {"id": "bc5", "name": "4...Bc5: the Classical", "key": 8, "moves": [
                ("e4", "", ""), ("e5", "", ""), ("Nf3", "", ""), ("Nc6", "", ""), ("d4", "", ""), ("exd4", "", ""),
                ("Nxd4", "Your knight is in the centre.", ""),
                ("Bc5", "Black attacks your knight at once.", "c5d4:r"),
                ("Nxc6", "Trade before Black can build up on d4.", ""),
                ("Qf6", "The point of Black's idea: threatening mate-style pressure on f2, so Black recaptures later.", "f6f2:r"),
                ("Qd2", "Covers f2 and keeps the queen safe. Now Black has to recapture on c6.", "d2f2:b"),
                ("dxc6", "Opens lines for Black's bishop and queen.", ""),
                ("Nc3", "Develop. You will castle and use your healthier pawns later.", "c3d5:b"),
                ("Be6", "Black develops and covers d5.", ""),
                ("Na4", "Hit the bishop. Trading it removes Black's best attacking piece.", "a4c5:r"),
                ("Rd8", "Black counterattacks your queen along the d-file.", "d8d2:r"),
                ("Bd3", "Block the file and develop at the same time.", ""),
                ("Bd4", "The bishop avoids the trade.", ""),
                ("O-O", "King safe. Next c3 kicks the bishop away; you have the better pawns.", "c2c3:y"),
            ]},
            {"id": "nf6", "name": "4...Nf6: the Mieses Variation", "key": 8, "moves": [
                ("e4", "", ""), ("e5", "", ""), ("Nf3", "", ""), ("Nc6", "", ""), ("d4", "", ""), ("exd4", "", ""),
                ("Nxd4", "", ""),
                ("Nf6", "Black hits your e4 pawn.", "f6e4:r"),
                ("Nxc6", "Trade first so the knight on f6 can be chased with tempo.", ""),
                ("bxc6", "Black takes toward the centre.", ""),
                ("e5", "Gain space and kick the knight.", "e5f6:r"),
                ("Qe7", "Pins your e-pawn to the king.", "e7e5:r"),
                ("Qe2", "Unpin. Your queen also defends e5.", "e2e5:b"),
                ("Nd5", "The knight's best square.", ""),
                ("c4", "Kick it again. Every tempo counts.", "c4d5:r"),
                ("Ba6", "Black pins the c4 pawn to your queen.", "a6c4:r"),
                ("b3", "Defend c4 calmly. You have more space; Black's queenside pawns are broken.", "b3c4:b"),
            ]},
            {"id": "fourknights", "name": "Against 2...Nf6 3.Nc3 Nc6: Four Knights Scotch", "key": 6, "moves": [
                ("e4", "", ""), ("e5", "", ""), ("Nf3", "", ""),
                ("Nf6", "The Petrov. In your games you answer 3.Nc3, which is fine.", ""),
                ("Nc3", "", ""),
                ("Nc6", "Now it is the Four Knights.", ""),
                ("d4", "Play the Scotch idea anyway: open the centre.", "d4e5:r"),
                ("exd4", "", ""),
                ("Nxd4", "", ""),
                ("Bb4", "Black pins your c3 knight and pressures e4.", "b4c3:r f6e4:r"),
                ("Nxc6", "Trade first so Black recaptures with a pawn away from the centre.", ""),
                ("bxc6", "", ""),
                ("Bd3", "Defend e4 with a developing move. Do not grab material here.", "d3e4:b"),
                ("d5", "Black strikes at e4.", "d5e4:r"),
                ("exd5", "Release the tension.", ""),
                ("cxd5", "", ""),
                ("O-O", "Castle. The c3 knight is still pinned, but nothing is hanging.", ""),
                ("O-O", "", ""),
                ("Bg5", "Pin the f6 knight, which defends d5. This is the main plan: pressure d5.", "g5f6:r f6d5:b"),
                ("c6", "Black bolsters d5.", "c6d5:b"),
                ("Qf3", "Add pressure on f6 and get ready for Ne2-d4 or Rae1.", "f3f6:r"),
            ]},
            {"id": "elephant", "name": "Against 2...d5: take with the e-pawn", "key": 4, "moves": [
                ("e4", "", ""), ("e5", "", ""), ("Nf3", "", ""),
                ("d5", "The Elephant Gambit. In your games 3.Nxe5 went badly (0 of 2).", ""),
                ("exd5", "Take the pawn with the pawn. Now it is White who is a pawn up, and e5 is still attacked.", "f3e5:r"),
                ("e4", "Black's usual follow-up: kick your knight.", "e4f3:r"),
                ("Qe2", "Hit the e4 pawn and pin it to the king: it can't capture or move freely.", "e2e4:r"),
                ("Nf6", "Black defends e4.", "f6e4:b"),
                ("d3", "Undermine e4 again. Black can't hold it.", "d3e4:r"),
                ("Be7", "Black gets out of the pin and gets ready to castle.", ""),
                ("dxe4", "Win the pawn. You are a pawn up with a safe position.", ""),
                ("O-O", "", ""),
                ("Nc3", "Develop and protect the extra d5 pawn.", "c3d5:b"),
            ]},
            {"id": "scandi", "name": "Against 1...d5: take it", "key": 2, "moves": [
                ("e4", "", ""),
                ("d5", "The Scandinavian. In your games 2.Nc3 dxe4 lost both times.", "d5e4:r"),
                ("exd5", "Take. Black has to spend a queen move to win the pawn back.", ""),
                ("Qxd5", "", ""),
                ("Nc3", "Develop with a threat to the queen.", "c3d5:r"),
                ("Qa5", "The main retreat.", ""),
                ("d4", "Take the centre while the queen is offside.", ""),
                ("Nf6", "", ""),
                ("Nf3", "Develop toward the centre.", ""),
                ("Bf5", "Black's best piece comes out.", ""),
                ("Bc4", "Active bishop, pointing at f7.", "c4f7:r"),
                ("c6", "Gives the queen a way home and covers d5.", ""),
                ("Bd2", "Unpins the c3 knight (no more …Bb4 ideas) and threatens Nd5 hitting the queen.", "c3d5:y"),
                ("e6", "", ""),
                ("Qe2", "Prepare castling queenside and d4-d5 or Ne5 ideas. You lead in development.", "e1c1:y"),
            ]},
        ],
    },
    # ================================================================== WHITE: new, the Italian
    {
        "id": "italian", "name": "Italian Game", "side": "w", "kind": "new",
        "tagline": "Same first two moves as your Scotch. On move 3 you choose.",
        "idea": "Develop the bishop to c4 aiming at f7, castle, then break with c3 and d4 when you are ready. "
                "It is slower than the Scotch, so it suits opponents who know the Scotch lines or games where you want a calm start.",
        "transition": "Your Scotch and the Italian start 1.e4 e5 2.Nf3 Nc6. Choose 3.d4 for a fast, open game and 3.Bc4 for a slower build-up. "
                      "They meet again: 3.d4 exd4 4.Bc4 (the Scotch Gambit) Bc5 5.c3 Nf6 6.cxd4 Bb4+ 7.Bd2 is exactly the Italian main line below.",
        "plans": ["Bishop on c4, then b3, always eyeing f7", "c3 and d4 for a big centre", "Castle, Re1, and the knight route Nbd2-f1-g3"],
        "chapters": [
            {"id": "giuoco", "name": "3...Bc5: Giuoco Piano with c3 and d4", "key": 6, "moves": [
                ("e4", "", ""), ("e5", "", ""), ("Nf3", "", ""), ("Nc6", "", ""),
                ("Bc4", "The Italian. The bishop aims at f7, the weakest square near Black's king.", "c4f7:r"),
                ("Bc5", "Black mirrors you and aims at f2.", "c5f2:r"),
                ("c3", "Prepare d4. The pawn also takes d4 away from Black's knight and bishop.", "c3d4:b d2d4:y"),
                ("Nf6", "Black attacks e4.", "f6e4:r"),
                ("d4", "Strike now: the centre opens while your bishop is already active.", "d4e5:r d4c5:r"),
                ("exd4", "", ""),
                ("cxd4", "A big pawn centre, and the c5 bishop is attacked.", "d4c5:r"),
                ("Bb4+", "Black checks to get out with tempo.", "b4e1:r"),
                ("Bd2", "Block with a bishop and offer a trade. Calm and good.", ""),
                ("Bxd2+", "", ""),
                ("Nbxd2", "Recapture with the knight: it defends e4.", "d2e4:b"),
                ("d5", "Black has to break your centre or be squeezed.", "d5e4:r d5c4:r"),
                ("exd5", "", ""),
                ("Nxd5", "", ""),
                ("Qb3", "Two pieces now hit d5, and the queen x-rays f7.", "b3d5:r c4d5:r"),
                ("Nce7", "Black holds d5.", "e7d5:b"),
                ("O-O", "Castle. Your rooks go to e1 and c1 for a lasting initiative.", ""),
                ("O-O", "", ""),
                ("Rfe1", "Rook to the open file. You have the more active pieces; the isolated d4 pawn gives your pieces squares.", "e1e7:r"),
            ]},
            {"id": "twoknights", "name": "3...Nf6: Two Knights, the safe 4.d3", "key": 6, "moves": [
                ("e4", "", ""), ("e5", "", ""), ("Nf3", "", ""), ("Nc6", "", ""), ("Bc4", "", ""),
                ("Nf6", "Black attacks e4 instead of copying you.", "f6e4:r"),
                ("d3", "Protect e4 calmly. No gambits, no traps to learn: just a healthy position.", "d3e4:b"),
                ("Be7", "", ""),
                ("O-O", "", ""),
                ("O-O", "", ""),
                ("Re1", "Back up e4 and free f1 for the knight.", "e1e4:b"),
                ("d6", "", ""),
                ("c3", "Prepares d4 later and gives the bishop a retreat on c2 after Bb3.", "d3d4:y"),
                ("Na5", "Black wants to trade your best bishop.", "a5c4:r"),
                ("Bb3", "Keep it, still aiming at f7. If …Nxb3, axb3 opens your a-file.", "b3f7:r"),
                ("Nxb3", "", ""),
                ("axb3", "", ""),
                ("c5", "", ""),
                ("Nbd2", "Start the knight route d2-f1-g3 toward Black's king.", "d2f1:y"),
            ]},
            {"id": "bridge", "name": "The bridge: Scotch Gambit into the Italian", "key": 7, "moves": [
                ("e4", "", ""), ("e5", "", ""), ("Nf3", "", ""), ("Nc6", "", ""),
                ("d4", "This starts as your Scotch.", ""),
                ("exd4", "", ""),
                ("Bc4", "Instead of Nxd4, develop the bishop. Now you are in Italian territory: the Scotch Gambit.", "c4f7:r"),
                ("Bc5", "The most natural reply: keep the extra pawn for now.", ""),
                ("c3", "Offer a second pawn to get it back with a big centre.", "c3d4:r"),
                ("Nf6", "", ""),
                ("cxd4", "Your centre is back.", "d4c5:r"),
                ("Bb4+", "", ""),
                ("Bd2", "This is the same position as the Giuoco Piano main line. One plan, two ways in.", ""),
                ("Bxd2+", "", ""),
                ("Nbxd2", "", ""),
                ("d5", "", ""),
                ("exd5", "", ""),
                ("Nxd5", "", ""),
                ("Qb3", "Same idea as before: hit d5 twice.", "b3d5:r"),
            ]},
            {"id": "shilling", "name": "Trap to avoid: 3...Nd4", "key": 6, "moves": [
                ("e4", "", ""), ("e5", "", ""), ("Nf3", "", ""), ("Nc6", "", ""), ("Bc4", "", ""),
                ("Nd4", "A trap that wins a lot of quick games: it leaves e5 hanging on purpose.", "d4f3:r"),
                ("Nxd4", "Take the knight. Do NOT play Nxe5?: …Qg5 hits e5 and g2, and Nxf7 Qxg2 Rf1 Qxe4+ Be2 Nf3 is mate.", "f3e5:y"),
                ("exd4", "", ""),
                ("O-O", "Castle and you are simply better: Black wasted two knight moves.", ""),
                ("Bc5", "Natural, but the bishop on c5 is loose.", ""),
                ("Bxf7+", "A tactic: the king must take, then a queen check wins the c5 bishop's support.", "c4f7:r"),
                ("Kxf7", "", ""),
                ("Qh5+", "Check, and the queen also attacks c5.", "h5c5:r"),
                ("g6", "", ""),
                ("Qxc5", "You won the pawn back with interest: two pawns for nothing soon, and Black's king has lost castling.", ""),
                ("d6", "", ""),
                ("Qxd4", "Two pawns up.", ""),
            ]},
        ],
    },
    # ================================================================== BLACK: your Caro-Kann
    {
        "id": "caro", "name": "Caro-Kann Defence", "side": "b", "kind": "yours",
        "tagline": "Your answer to 1.e4: 1...c6 and 2...d5.",
        "idea": "Support …d5 with the c-pawn, get the light-squared bishop out to f5 or g4 before …e6, then build a rock-solid position. "
                "When the centre opens, recapture toward the centre with pawns.",
        "plans": ["…d5 supported by …c6", "Bishop out (…Bf5 or …Bg4) before …e6", "Pawn structure first, then …Nd7, …Ngf6, …Be7/…Bd6"],
        "chapters": [
            {"id": "nf3x", "name": "2.Nf3 d5 3.exd5: take back with the pawn", "key": 5, "moves": [
                ("e4", "", ""),
                ("c6", "The Caro-Kann: prepare …d5.", "c6d5:b"),
                ("Nf3", "Your most common opponent move (12 games).", ""),
                ("d5", "", "d5e4:r"),
                ("exd5", "", ""),
                ("cxd5", "Take back with the PAWN. In 3 of your games you played 3...Qxd5 and scored 1/3: after Nc3 your queen gets chased and you lose time.",
                 "d5d4:b"),
                ("d4", "", ""),
                ("Nc6", "Develop, and add pressure on d4.", "c6d4:r"),
                ("c3", "", ""),
                ("Nf6", "", ""),
                ("Bd3", "", ""),
                ("Bg4", "The Caro bishop comes out before …e6, and pins the f3 knight.", "g4f3:r"),
                ("O-O", "", ""),
                ("e6", "Now the pawn chain is complete and the bishop is outside it.", ""),
            ]},
            {"id": "twoknights", "name": "2.Nf3 d5 3.Nc3: the Two Knights", "key": 5, "moves": [
                ("e4", "", ""), ("c6", "", ""), ("Nf3", "", ""), ("d5", "", ""),
                ("Nc3", "White keeps the tension. In your games 3...Nf6 lost both times: 4.e5 kicks the knight.", "e4e5:y"),
                ("Bg4", "Pin the f3 knight first. This is the standard answer.", "g4f3:r"),
                ("h3", "", "h3g4:r"),
                ("Bxf3", "Give the bishop for the knight: your pawns will be on light squares, so that bishop matters less here.", ""),
                ("Qxf3", "", ""),
                ("e6", "Solid. Next …Nf6 or …Nd7 and …Bc5/…Bd6.", ""),
                ("d3", "", ""),
                ("Nd7", "Keeps …Ngf6 flexible and supports …e5 later.", ""),
                ("Bd2", "", ""),
                ("Ngf6", "Develop and castle next. You have a very solid position.", ""),
            ]},
            {"id": "bc4", "name": "2.Bc4: hit the bishop with …d5", "key": 4, "moves": [
                ("e4", "", ""), ("c6", "", ""),
                ("Bc4", "A natural move that runs into …d5.", ""),
                ("d5", "Gain time on the bishop.", "d5c4:r"),
                ("exd5", "", ""),
                ("cxd5", "", ""),
                ("Bb3", "This retreat beat you twice. Don't panic: you have the centre.", ""),
                ("Nf6", "Develop and keep d5 guarded.", "f6d5:b"),
                ("Nf3", "", ""),
                ("Nc6", "Both knights out. You'll follow with …e6, …Bd6 and castling, or …Bg4.", ""),
                ("O-O", "", ""),
                ("Bg4", "Pin the knight and bring the bishop out before …e6.", "g4f3:r"),
                ("h3", "", ""),
                ("Bh5", "Keep the pin. You have a pleasant, central position.", ""),
            ]},
            {"id": "classical", "name": "2.d4 d5 3.Nc3: the Classical", "key": 5, "moves": [
                ("e4", "", ""), ("c6", "", ""),
                ("d4", "The main line. It also comes after 1.d4 c6 2.e4 (you lost both of those games).", ""),
                ("d5", "", "d5e4:r"),
                ("Nc3", "", "c3e4:b"),
                ("dxe4", "Take: the pawn can't be held on d5 for ever.", ""),
                ("Nxe4", "", ""),
                ("Bf5", "The signature move: bishop out and hitting the knight.", "f5e4:r"),
                ("Ng3", "", "g3f5:r"),
                ("Bg6", "", ""),
                ("h4", "White wants to trap or weaken the bishop.", "h4h5:y"),
                ("h6", "Give the bishop a home on h7.", "g6h7:y"),
                ("Nf3", "", ""),
                ("Nd7", "Stops Ne5 and keeps …Ngf6 ready.", "d7e5:b"),
                ("h5", "", ""),
                ("Bh7", "", ""),
                ("Bd3", "", ""),
                ("Bxd3", "Trade the bishops. Your position is solid and easy to play.", ""),
                ("Qxd3", "", ""),
                ("e6", "Close the centre and develop next with …Ngf6, …Be7 or …Qc7.", ""),
            ]},
            {"id": "advance", "name": "2.d4 d5 3.e5: the Advance", "key": 5, "moves": [
                ("e4", "", ""), ("c6", "", ""), ("d4", "", ""), ("d5", "", ""),
                ("e5", "White grabs space.", ""),
                ("Bf5", "Bishop out first, before …e6 shuts it in.", ""),
                ("Nf3", "", ""),
                ("e6", "", ""),
                ("Be2", "", ""),
                ("c5", "Hit the base of White's chain: d4. This is your counterplay.", "c5d4:r"),
                ("O-O", "", ""),
                ("Nc6", "More pressure on d4.", "c6d4:r"),
                ("c3", "", ""),
                ("cxd4", "", ""),
                ("cxd4", "", ""),
                ("Nge7", "The knight goes to f5 or c6 squares to attack d4 again.", "e7f5:y"),
            ]},
            {"id": "exchange", "name": "2.d4 d5 3.exd5: the Exchange", "key": 5, "moves": [
                ("e4", "", ""), ("c6", "", ""), ("d4", "", ""), ("d5", "", ""),
                ("exd5", "", ""),
                ("cxd5", "Always toward the centre.", ""),
                ("Bd3", "", ""),
                ("Nc6", "", ""),
                ("c3", "", ""),
                ("Nf6", "", ""),
                ("Bf4", "", ""),
                ("Bg4", "The bishop comes out before …e6.", "g4d1:r"),
                ("Qb3", "White hits b7.", "b3b7:r"),
                ("Qd7", "Defend b7 calmly. Then …e6, …Bd6 and castle.", "d7b7:b"),
            ]},
        ],
    },
    # ================================================================== BLACK: new, the Slav
    {
        "id": "slav", "name": "Slav Defence", "side": "b", "kind": "new",
        "tagline": "Your Caro-Kann, against 1.d4, 1.c4 and 1.Nf3.",
        "idea": "The same plan you already know from the Caro-Kann: …d5 supported by …c6, the light-squared bishop out to f5 or g4 before …e6, "
                "a solid pawn triangle, then develop and castle.",
        "transition": "You already play …c6 and …d5 against 1.d4 in some games, and you have also tried 1...e5 (the Englund), which is unsound. "
                      "With the Slav, 1.e4 gets the Caro-Kann and everything else gets the same structure: one set of ideas for every opening. "
                      "If White plays 1.d4 c6 2.e4, you are in your Caro-Kann.",
        "plans": ["…d5 and …c6", "Bishop to f5 (or g4) before …e6", "…e6, …Nbd7, …Bd6/…Be7, castle; break with …c5 or …e5 later"],
        "chapters": [
            {"id": "main", "name": "2.c4: the main Slav", "key": 4, "moves": [
                ("d4", "", ""),
                ("d5", "Claim the centre.", ""),
                ("c4", "The Queen's Gambit: White offers a pawn to pull d5 away.", "c4d5:r"),
                ("c6", "The Slav. Defend d5 with a pawn and keep the c8 bishop's diagonal open (unlike …e6).", "c6d5:b"),
                ("Nf3", "", ""),
                ("Nf6", "", ""),
                ("Nc3", "", ""),
                ("dxc4", "Now take: White has to spend time winning the pawn back, and you get …Bf5 in.", ""),
                ("a4", "Stops …b5, which would keep the pawn.", ""),
                ("Bf5", "The Caro-Kann bishop move. It is outside the pawn chain before …e6.", "f5b1:r"),
                ("e3", "", ""),
                ("e6", "", ""),
                ("Bxc4", "", ""),
                ("Bb4", "Pin the c3 knight so e4 is harder to play.", "b4c3:r"),
                ("O-O", "", ""),
                ("O-O", "Both kings safe. Your bishop on f5 is active; you have a very solid game.", ""),
            ]},
            {"id": "london", "name": "Against the London (2.Bf4)", "key": 4, "moves": [
                ("d4", "", ""), ("d5", "", ""),
                ("Bf4", "The London. You scored 5 out of 5 against it, so keep the same idea.", ""),
                ("c6", "Your usual move: secure d5, and keep …Qb6 hitting b2 in reserve.", "d8b6:y"),
                ("e3", "", ""),
                ("Bf5", "Mirror White: bishop out before …e6.", ""),
                ("Nf3", "", ""),
                ("e6", "", ""),
                ("Bd3", "White offers a bishop trade.", "d3f5:r"),
                ("Bxd3", "Take: White's light-squared bishop was its best minor piece.", ""),
                ("Qxd3", "", ""),
                ("Nd7", "Knight to d7 keeps …Ngf6 and …e5 ideas.", "d7e5:y"),
                ("O-O", "", ""),
                ("Ngf6", "", ""),
                ("Nbd2", "", ""),
                ("Be7", "Castle next. Equal and very solid.", ""),
            ]},
            {"id": "exslav", "name": "Exchange Slav (3.cxd5)", "key": 5, "moves": [
                ("d4", "", ""), ("d5", "", ""), ("c4", "", ""), ("c6", "", ""),
                ("cxd5", "White makes the position symmetrical.", ""),
                ("cxd5", "", ""),
                ("Nc3", "", ""),
                ("Nf6", "", ""),
                ("Bf4", "", ""),
                ("Nc6", "", ""),
                ("e3", "", ""),
                ("Bf5", "The bishop comes out before …e6, as always.", ""),
                ("Nf3", "", ""),
                ("e6", "", ""),
                ("Qb3", "White hits b7.", "b3b7:r"),
                ("Bb4", "Counterattack: pin the c3 knight. b7 is not really hanging because of …Bxc3+ and …Rb8 ideas.", "b4c3:r"),
            ]},
            {"id": "reti", "name": "Against 1.Nf3: same setup", "key": 2, "moves": [
                ("Nf3", "You scored 1 out of 4 against 1.Nf3. Use the Slav setup.", ""),
                ("d5", "", ""),
                ("g3", "", ""),
                ("Nf6", "", ""),
                ("Bg2", "", ""),
                ("c6", "The Slav triangle: d5 is secure and the long diagonal is blunted.", "c6d5:b"),
                ("O-O", "", ""),
                ("Bg4", "The bishop comes out before …e6 again.", "g4f3:r"),
                ("d3", "", ""),
                ("Nbd7", "", ""),
                ("Nbd2", "", ""),
                ("e5", "Now take the centre. Your bishops point at White's king.", ""),
            ]},
        ],
    },
]


def course(cid):
    return next((c for c in COURSES if c["id"] == cid), None)


def _sans(ch):
    return [m[0] for m in ch["moves"]]


# ---------------------------------------------------------------- facts for Groq's "why this move" explanation
PIECE = {chess.PAWN: "pawn", chess.KNIGHT: "knight", chess.BISHOP: "bishop", chess.ROOK: "rook", chess.QUEEN: "queen", chess.KING: "king"}
CENTRE = (chess.D4, chess.E4, chess.D5, chess.E5)


def ply_name(i, san):
    return f"{i // 2 + 1}.{san}" if i % 2 == 0 else f"{i // 2 + 1}...{san}"


def board_facts(b, m):
    """What a move does on the board, from the rules alone: where the piece goes, what it develops, controls, attacks and opens."""
    san, p = b.san(m), b.piece_at(m.from_square)
    a = b.copy(stack=False)
    a.push(m)
    out = []
    if b.is_castling(m):
        out.append(f"{san} castles: the king moves away from the centre and the rook joins the game.")
    else:
        cap = b.piece_at(m.to_square) or (chess.Piece(chess.PAWN, not p.color) if b.is_en_passant(m) else None)
        out.append(f"{san} moves the {PIECE[p.piece_type]} from {chess.square_name(m.from_square)} to {chess.square_name(m.to_square)}"
                   + (f", capturing a {PIECE[cap.piece_type]}" if cap else "") + ".")
        home = 0 if p.color == chess.WHITE else 7
        if p.piece_type in (chess.KNIGHT, chess.BISHOP) and chess.square_rank(m.from_square) == home:
            out.append(f"It develops the {PIECE[p.piece_type]} from its starting square.")
        att = a.attacks(m.to_square)
        centre = [chess.square_name(s) for s in CENTRE if s in att or (p.piece_type != chess.PAWN and s == m.to_square)]
        if p.piece_type == chess.PAWN and m.to_square in CENTRE:
            centre = [chess.square_name(m.to_square)] + centre
        if centre:
            out.append(f"It puts its weight on the centre: {', '.join(dict.fromkeys(centre))}.")
        hits = [f"the {PIECE[a.piece_at(s).piece_type]} on {chess.square_name(s)}" for s in att
                if a.piece_at(s) and a.piece_at(s).color != p.color and a.piece_at(s).piece_type != chess.KING]
        if hits:
            out.append(f"From {chess.square_name(m.to_square)} it attacks {', '.join(hits[:3])}.")
        guards = [f"the {PIECE[a.piece_at(s).piece_type]} on {chess.square_name(s)}" for s in att
                  if a.piece_at(s) and a.piece_at(s).color == p.color and a.piece_at(s).piece_type != chess.KING
                  and a.is_attacked_by(not p.color, s)]
        if guards:
            out.append(f"It defends {', '.join(guards[:2])}, which the opponent attacks.")
        for s in chess.SquareSet(b.occupied_co[p.color]):
            q = b.piece_at(s)
            if s != m.from_square and q.piece_type in (chess.BISHOP, chess.QUEEN, chess.ROOK):
                gain = len(a.attacks(s)) - len(b.attacks(s))
                newly = [t for t in a.attacks(s) if t not in b.attacks(s) and a.piece_at(t) and a.piece_at(t).color != p.color
                         and a.piece_at(t).piece_type != chess.KING]
                if newly:   # a discovered attack: moving away uncovers this piece's line onto an enemy piece
                    out.append(f"Moving the {PIECE[p.piece_type]} away opens the line of the {PIECE[q.piece_type]} on {chess.square_name(s)}, "
                               f"which now attacks the {PIECE[a.piece_at(newly[0]).piece_type]} on {chess.square_name(newly[0])} (a discovered attack).")
                elif gain >= 3:
                    out.append(f"It opens a line for the {PIECE[q.piece_type]} on {chess.square_name(s)} ({gain} more squares).")
    if a.is_check():
        out.append("It gives check.")
    return out


def move_facts(cid, chid, i, learn):
    """Facts about move i of a chapter for Groq: the course's idea, the lesson's own note, and what the move does on the board.
    Returns (facts, fen_before, fen_after, uci). In Practice the later moves of the line and the plans stay out."""
    c = course(cid)
    ch = c and next((x for x in c["chapters"] if x["id"] == chid), None)
    if not ch or not 0 <= i < len(ch["moves"]):
        raise ValueError("No such lesson move.")
    b = chess.Board()
    for san, _, _ in ch["moves"][:i]:
        b.push_san(san)
    san, note, _ = ch["moves"][i]
    m = b.parse_san(san)
    you = (b.turn == chess.WHITE) == (c["side"] == "w")
    side = "White" if b.turn == chess.WHITE else "Black"
    facts = [f"Opening course: {c['name']}. The player plays {'White' if c['side'] == 'w' else 'Black'}. Chapter: {ch['name']}.",
             f"The idea of the opening: {c['idea']}",
             f"The move to explain is {ply_name(i, san)}, played by {side}, " + ("the player." if you else "the player's opponent. The opening idea above is the player's plan, not the opponent's: "
                                                  "explain why this is a sensible reply for the opponent and what it means for the player."),
             f"Line so far: {_line(ch, i)}" if i else "It is the first move of the game."]
    if note:
        facts.append(f"The lesson's note on {san}: {note}")
    facts += board_facts(b, m)
    if learn:
        if c.get("plans"):
            facts.append("The player's plans in this opening: " + "; ".join(c["plans"]) + ".")
        nxt = ch["moves"][i + 1:i + 3]
        if nxt:
            facts.append("The line continues: " + " ".join(ply_name(i + 1 + k, x[0]) for k, x in enumerate(nxt)) + ".")
    a = b.copy(stack=False)
    a.push(m)
    return facts, b.fen(), a.fen(), m.uci()


def _line(ch, i):
    return " ".join(ply_name(k, x[0]) if k % 2 == 0 else x[0] for k, x in enumerate(ch["moves"][:i])) + "."


# ---------------------------------------------------------------- your games
FAMILY = re.compile(r"^(.*?\b(?:Defense|Defence|Game|Opening|Gambit|Attack|System))\b")


def family(name):
    if not name:
        return "Unknown"
    m = FAMILY.match(name)
    return (m.group(1) if m else " ".join(name.split()[:3])).strip()


def _san_epd(pgn, n=30):
    """The game's first n moves in SAN, and epds[i] = the position after i plies (epds[0] = start)."""
    g = chess.pgn.read_game(io.StringIO(pgn))
    if g is None:
        return [], []
    b = g.board()
    sans, epds = [], [b.epd()]
    for m in list(g.mainline_moves())[:n]:
        sans.append(b.san(m))
        b.push(m)
        epds.append(b.epd())
    return sans, epds


def _key_epd(ch):
    b = chess.Board()
    for san in _sans(ch)[:ch["key"]]:
        b.push_san(san)
    return b.epd()


KEY_EPD = {(c["id"], ch["id"]): _key_epd(ch) for c in COURSES for ch in c["chapters"]}


def personal(user, reviewed=None):
    """reviewed: {game id: review dict} for games that were analysed (for opening accuracy and errors)."""
    games = chesscom.recent(user, 200, None) if user else []   # no chess.com username yet: the courses alone
    reviewed = reviewed or {}
    fams = {"w": collections.defaultdict(lambda: {"games": 0, "w": 0, "d": 0, "l": 0, "acc": [], "book": []}),
            "b": collections.defaultdict(lambda: {"games": 0, "w": 0, "d": 0, "l": 0, "acc": [], "book": []})}
    chapters = {}
    for c in COURSES:
        for ch in c["chapters"]:
            chapters[f"{c['id']}/{ch['id']}"] = {"games": 0, "w": 0, "d": 0, "l": 0, "left": collections.Counter(), "left_games": {}, "followed": []}
    errors = []
    for g in games:
        side = "w" if g["you_white"] else "b"
        f = fams[side][family(g.get("opening"))]
        f["games"] += 1
        f[{"win": "w", "draw": "d", "loss": "l"}.get(g["outcome"], "d")] += 1
        f["book"].append(g.get("book_plies") or 0)
        r = reviewed.get(g["id"])
        if r:
            ph = r["stats"]["you"]["phases"].get("opening") or {}
            if ph.get("accuracy") is not None:
                f["acc"].append(ph["accuracy"])
            for m in r["moves"]:
                if m["color"] == r["you"] and m["phase"] == "opening" and m["label"] in ("mistake", "blunder", "miss"):
                    errors.append({"game": g["id"], "ply": m["ply"], "san": m["san"], "best": m["best_san"], "label": m["label"],
                                   "opening": g.get("opening"), "opp": g["opp"], "end": g["end"], "side": side})
        sans, epds = _san_epd(g["pgn"])
        for c in COURSES:
            if c["side"] != side:
                continue
            for ch in c["chapters"]:
                line, key = _sans(ch), ch["key"]
                # Reaching the chapter's key position counts, by any move order (1.d4 c6 2.Bf4 d5 = 1.d4 d5 2.Bf4 c6).
                j = epds.index(KEY_EPD[(c["id"], ch["id"])]) if KEY_EPD[(c["id"], ch["id"])] in epds else -1
                if j < 0:
                    continue
                st = chapters[f"{c['id']}/{ch['id']}"]
                st["games"] += 1
                st[{"win": "w", "draw": "d", "loss": "l"}.get(g["outcome"], "d")] += 1
                # first difference after the key; if it was your move, that is a move to fix
                for i in range(key, len(line)):
                    gi = j + (i - key)
                    if gi >= len(sans):
                        break
                    if sans[gi] != line[i]:
                        if (i % 2 == 0) == (side == "w"):
                            k = (i, sans[gi])
                            st["left"][k] += 1
                            st["left_games"].setdefault(k, []).append({"id": g["id"], "outcome": g["outcome"]})
                        break
                else:
                    st["followed"].append(g["id"])
    out_f = {}
    for side, d in fams.items():
        rows = []
        for name, f in d.items():
            n = f["games"]
            rows.append({"name": name, "games": n, "w": f["w"], "d": f["d"], "l": f["l"],
                         "score": round(100 * (f["w"] + .5 * f["d"]) / n) if n else None,
                         "acc": round(sum(f["acc"]) / len(f["acc"]), 1) if f["acc"] else None, "reviewed": len(f["acc"]),
                         "book": round(sum(f["book"]) / n / 2, 1) if n else None})
        rows.sort(key=lambda r: -r["games"])
        out_f[side] = rows
    out_c = {}
    for k, st in chapters.items():
        cid, chid = k.split("/")
        ch = next(x for x in course(cid)["chapters"] if x["id"] == chid)
        line = _sans(ch)
        fixes = []
        for (i, san), n in st["left"].most_common(4):
            gs = st["left_games"][(i, san)]
            fixes.append({"ply": i, "played": san, "book": line[i], "count": n,
                          "score": round(100 * sum(1 if x["outcome"] == "win" else .5 if x["outcome"] == "draw" else 0 for x in gs) / len(gs)),
                          "games": [x["id"] for x in gs][:5]})
        n = st["games"]
        out_c[k] = {"games": n, "w": st["w"], "d": st["d"], "l": st["l"],
                    "score": round(100 * (st["w"] + .5 * st["d"]) / n) if n else None, "fixes": fixes}
    errors.sort(key=lambda e: e["end"] or 0, reverse=True)
    totals = {s: sum(r["games"] for r in rows) for s, rows in out_f.items()}
    return {"families": out_f, "totals": totals, "chapters": out_c, "errors": errors[:12], "games": len(games)}


def public():
    """The courses for the page (everything is already plain data)."""
    return COURSES
