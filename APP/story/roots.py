"""Where a player's character comes from. Their home, their reason and their family are settled at birth and stand on the slip.

The game master has them in the records and still now and then hands the character a father who never was, because somebody in
the story is looking for one. So whatever a passage states about that past is held against the slip before anything is built on
it, and a paragraph that has it wrong is put right. A name of their kin that the story has lent to somebody else is changed.
"""
from __future__ import annotations

import re

from factory_authoring import names

from . import mortal

KIN = "father|mother|parents?|brothers?|sisters?|sons?|daughters?|child|children|wife|husband|cousins?|uncles?|aunts?|grand(?:father|mother|parents?|son|daughter)|family|kin|orphan|widow|widower"
TOUCHED = re.compile(rf"\b(?:{KIN}|village|hometown|born|raised|grew up|childhood|came from|come from|years ago|when you were|before you came)\b", re.I)
TITLE = re.compile(r"\b(?:Second |Third |Old |Quarter )?(?:Uncle|Aunt|Auntie|Brother|Sister|Cousin|Father|Mother|Grandfather|Grandmother) [A-Z]\w+")  # what half the town is called
YOU = re.compile(r"\byou(?:r|rs|'re|'ve)?\b", re.I)
SENTENCE = re.compile(r'(?<=[.!?])["”]?\s+')

HELD = "Settled: {settled}\nPassage: {passage}\nAnswer:"
_REN = "Pei Ren, man of 19, from the salt pans at Oxbow. Pei Ren wants to pay off a debt. Family: Mother, Shu, rakes salt; a sister, Nian, married into the next village. Father, Dong, drowned nine years ago."
_YIN = "Mo Yin, woman of 22, from a lime kiln on the Tarn road. Mo Yin was told that she would never pass. Family: None. She was left at the kiln as a baby, and the kiln master, old Fu, raised her."
JUDGE = """You check a story that is told to "you". The past of "you" is settled: home, family and what brought them here. Does the passage state something else about it, in its own voice or out of somebody's mouth? SO if what it states agrees or adds something small that fits, and also if it states nothing: a question, a guess, a threat, other people's families, and whatever has happened since they came here. WRONG if it says otherwise, or gives them kin whom nobody has settled. Half the town is called Uncle, Auntie, Brother or Cousin and is nobody's kin. For WRONG write what the passage has it that, and what is so instead.

""" + "\n\n".join(HELD.format(settled=settled, passage=passage) + " " + answer for settled, passage, answer in (
    (_REN, "The rope-maker lays his knife down. \"Your father went up that stair and never came down,\" he says. \"I sold him the rope.\"", "WRONG | their father climbed the stair and never came back | their father, Dong, drowned nine years ago and never climbed"),
    (_REN, "You are nineteen, with salt in the cracks of your hands, and you have walked twelve days from Oxbow. The debt was your father's, eleven silver, and it has grown every year since he drowned. The trial begins here at dawn.", "SO"),
    (_REN, "\"And who waits for you at home?\" the clerk asks, with his brush already wet. \"A father? A wife?\"", "SO"),
    (_REN, "The wind smells of the pans at Oxbow, where your mother is raking at this hour. The carter spits. \"Salt people,\" he says.", "SO"),
    (_REN, "He licks his thumb and turns the page. \"Four measures of rice, on your son's name. He has made his mark here, see, a small one.\"", "WRONG | they have a son who made his mark for rice | they have no children, only their mother, Shu, and a sister, Nian"),
    (_YIN, "\"Nobody sleeps in the boat shed,\" says Uncle Tan. You put your bundle down between him and Sister Hua, who has moved her feet to make room.", "SO"),
    (_REN, "The girl holds on to her brother's sleeve and looks at you. \"Our mother said to wait here,\" she says. \"That was yesterday.\"", "SO"),
    (_REN, "From the bottom of the well your father's voice says your name, twice, the way he said it before the water took him. The rope moves.", "SO"),
    (_YIN, "The old woman takes your chin in her hand. \"You have your mother's eyes. She danced in this house, and she owed me for the shoes.\"", "WRONG | their mother danced in this house and had debts | nobody knows who their mother was, since they were left at the kiln as a baby"),
    (_YIN, "\"Sign, or I send word to the Tarn road,\" says the bailiff, \"and your master pays for the cart.\" Behind him two children fight over a melon rind.", "SO"),
    (_YIN, "You sleep badly. Your brother used to hum in the dark, and the pipe in the wall hums like him.", "WRONG | they had a brother who hummed in the dark | they have no brother and were raised by the kiln master, old Fu"),
    (_YIN, "\"Kiln girl,\" says the porter. \"I can see it on your hands. Old Fu's, are you? He still beats them, I suppose.\"", "SO"),
    (_REN, "The scribe reads it out. \"Pei Ren, of the weavers' ward in the capital, only son.\" He holds the paper out to you. \"That is what stands here.\"", "WRONG | they are an only son from the capital | they come from the salt pans at Oxbow and have a sister, Nian")))
LENT = "Settled: {settled}\nPassage: {passage}\nWho is {name}?"
NAMESAKE = """You check a story that is told to "you". The family of "you" is settled. A name out of that family stands in the passage. Is it said of the very person in the family, or has the story given the same name to somebody else? KIN if it is the one in the family: "you" speak, think or are told of them, or it is told how "you" left them. ANOTHER MAN or ANOTHER WOMAN if it is somebody who lives here, works here, came here or went up the stair, for the family of "you" is dead or at home, far away.

""" + "\n\n".join(LENT.format(settled=settled, passage=passage, name=name) + " " + answer for settled, passage, name, answer in (
    (_REN, "Auntie Fan points her ladle at the boy. \"That one asks everybody who comes down about a girl called Nian,\" she says. \"No girl came down.\"", "Nian", "ANOTHER WOMAN"),
    (_REN, "\"I have a sister,\" you tell the boy. \"Nian. She married a man with four goats.\" He thinks about the goats.", "Nian", "KIN"),
    (_REN, "You are nineteen, with salt in the cracks of your hands. You left Oxbow before it was light, while Nian and Shu were still asleep, and walked for twelve days.", "Nian", "KIN"),
    (_REN, "Dong the porter puts his shoulder to the crate and swears at it. It does not move.", "Dong", "ANOTHER MAN"),
    (_REN, "The bailiff finds the line. \"Dong of Oxbow, eleven silver. The water had him before we did.\" He looks up at you.", "Dong", "KIN"),
    (_YIN, "A carter leans in at the door. \"Fu sent me,\" he says. \"The one with the kiln. He wants to know if you eat.\"", "Fu", "KIN"),
    (_YIN, "The bookmaker chalks up the next name. \"Fu, a rope-walker from the coast, nine to one.\" Somebody laughs.", "Fu", "ANOTHER MAN"),
    (_REN, "A girl called Nian is stacking bowls by the well. \"My brother says not to talk to candidates,\" she says and goes on stacking.", "Nian", "ANOTHER WOMAN"),
    (_REN, "You fold the letter to Shu and give the clerk two copper for the cart. He throws it on the pile.", "Shu", "KIN"),
    (_REN, "The woman at the well says that her name is Shu, and that the water is bad today.", "Shu", "ANOTHER WOMAN"),
    (_REN, "\"Four of you to a bunk,\" says Overseer Dong. He counts the heads again and gets the same number.", "Dong", "ANOTHER MAN")))
WHO = 'root ::= "KIN" | "ANOTHER MAN" | "ANOTHER WOMAN"'
SHAPE = 'root ::= "SO" | "WRONG |" cell " |" cell\ncell ::= (" they " | " their " | " nobody ") [^|*—\\n]+'
PARAGRAPH = 'root ::= ([^ P|*—\\n] | "P" [^a]) [^|*—\\n]+'  # or it begins with "Paragraph:"
AMISS = "Paragraph: {part}\nWrong in it: that {said}\nWhat is so: {so}\nPut right:"
RIGHT = """You put one thing right in a story that is told to "you". You get a paragraph, what is wrong in it about the past of "you", and what is so. Write the paragraph again. What was said wrongly of their kin is now said of somebody else: a man, a woman, whoever has the next bunk. Only where that makes no sense does it say what is so. All other sentences stay as they are, word for word.

""" + "\n\n".join(AMISS.format(part=part, said=said, so=so) + " " + answer for part, said, so, answer in (
    ("The rope-maker lays his knife down. \"Your father went up that stair and never came down,\" he says. \"I sold him the rope. Forty feet, and he never paid.\" He holds out his hand.", "their father climbed the stair and never came back", "their father, Dong, drowned nine years ago and never climbed",
     "The rope-maker lays his knife down. \"A man went up that stair in spring and never came down,\" he says. \"I sold him the rope. Forty feet, and he never paid. You sleep in his bunk.\" He holds out his hand."),
    ("You sleep badly. Your brother used to hum in the dark, and the pipe in the wall hums like him. Toward morning somebody tries the door.", "they had a brother who hummed in the dark", "they have no brother and were raised by the kiln master, old Fu",
     "You sleep badly. The man in the next bunk hums in the dark, and the pipe in the wall hums like him. Toward morning somebody tries the door."),
    ("You know rope. Your father twisted it on the quay at Lin, and you turned the wheel until you were ten. This one will hold.", "their father made rope on the quay at Lin", "they come from a lime kiln and were raised by the kiln master, old Fu",
     "You know rope. Old Fu hauled lime with it, and you spliced what the kiln burnt through. This one will hold."),
    ("\"Two silver for the name of whoever carried her out,\" the bailiff says. \"It was your uncle, Shen Po. Everybody on the quay knows it.\" He dips his brush and waits.", "their uncle, Shen Po, carried her out", "they have no uncle",
     "\"Two silver for the name of whoever carried her out,\" the bailiff says. \"It was a man called Shen Po. Everybody on the quay knows it, and you were on the quay.\" He dips his brush and waits.")))


def settled(one: dict) -> list[str]:
    """What stands about the life a character had before the story, for whoever writes on."""
    data = one["data"]
    return [f"From {data['home']}. {data['reason']}",
            *([f"Their family, and there is nobody else; whoever is not said to be dead is alive: {data['kin']}"] if data.get("kin") else []),  # whoever was born before families were on the slip has none there
            *([f"In the player's own words, which are true wherever the lines above say otherwise: {data['who']}"] if data.get("who") else [])]


def right(one: dict, known: list[str], passage: str, ask) -> str:
    """The passage, with nothing in it that gives the character another past than theirs. ``ask`` puts a question by itself."""
    slip = " ".join([f"{one['name']}, {'woman' if one['data']['lean'] == 'f' else 'man'} of {one['data']['age']}.", *settled(one), *known])
    for name in one["data"].get("kin_names", []):
        if re.search(rf"\b{name}\b", passage) and (who := ask(NAMESAKE, LENT.format(settled=slip, passage=passage, name=name), WHO)) != "KIN":
            passage = re.sub(rf"\b{name}\b", names.generate(mortal.chance.randrange(2**40), style="double", lean="f" if who == "ANOTHER WOMAN" else "m")["name"].split()[-1], passage)
    parts = passage.split("\n\n")
    for at, part in enumerate(parts):
        for _ in range(2 * any(YOU.search(said) and TOUCHED.search(TITLE.sub("", said)) for said in SENTENCE.split(part))):  # now and then it leaves half of it standing
            held = ask(JUDGE, HELD.format(settled=slip, passage=parts[at]), SHAPE).split(" | ")
            if held[0] == "SO":
                break
            parts[at] = ask(RIGHT, AMISS.format(part=parts[at], said=held[1].rstrip("."), so=held[2]), PARAGRAPH).strip()
    return "\n\n".join(parts)
