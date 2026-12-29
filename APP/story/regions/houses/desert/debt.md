# House
hosts: dead
name: Court of Weights
order: court
size: great
line: The court buys funeral debts. The family keeps its house and the dead work off the price on the salt road.
creed: A poor man should be able to bury his wife as well as a prince can. Show him exactly how far she will have to walk afterwards.
law: Strike off a day's debt for every day on the road, even at a standstill.
trial: Settle a disputed mile between a dead porter and a living creditor.
host: a woman who carries a folding scale
wears: a yellow cord round the waist
gives: a brass weight and a bed paid for until spring
enters: strikes the cost of the trial from the bill
pill: 20
reading: 4
chamber: 15
pay: 18 55 165
wants: books beasts

# Town
## Brass Mile
9 | 49 73 | between lines of loaded dead waiting for a living keeper
Factor Lu | A man of 54 with a red bead for each finger. | His mother's debt has gone up since she died.
A pair of scales hangs over every door. People come to buy back the last few miles of a loved one's road. The price goes up before the rains.
- A man holds a place in the queue for a silver coin.
- A bride brings her father's last bill to her wedding.
- A file of dead men still wears the flowers from a feast.
Gate: 5 | 0 | The Bearer of Scales | At dusk the guard weighs every load and opens the lighter gate first. | A salt train comes down the slope too fast to stop.

# Places
- house | Court of Weights | Brass pans cast round shadows.
- start | The Balance Inn | Beds hang from paired ropes.
- gate | The Mile Post | A groove takes a measuring cord.
- market | Salt Lane | Buyers lick the weights.
- hall | The Counting Floor | Beads run in grooves underfoot.
- mat | The Attic | The beds tilt towards the hall.
- books | The Paid Shelf | Bundles of bills smell of salt.
- chamber | The Pan | A brass roof bears down on the sitter.
- ring | The Beam | One end stands over a pool.
- yards | The Porters' Walk | Marks show each stride.
- kitchen | The Lean Pot | Each bowl weighs the same.

# People
- host | Heni | The Mile Post | A woman of 43 with a scale. | She wants to redeem her mother.
- clerk | Rul | The Counting Floor | A man of 24 with a shaved head. | He owes Heni a favour.
- judge | Factor Lu | The Counting Floor | A man of 54 with ten beads. | He suspects false interest.
- inn | Shala | The Balance Inn | A woman of 62 in yellow. | She keeps a free bed for mourners.
- mate | Kai Su | The Attic | A youth of 16 with a bent thumb. | He counts in his sleep.
- mate | Orla | The Attic | A girl of 17 with salt burns. | She hid her father's bill.
- master | Yara | The Porters' Walk | A woman of 51 with short steps. | She marches her father last.
- master | Meren | The Pan | A man of 39 with square nails. | He owes a prince a fortune.

# Head
## Treasurer Nalin
Buyer of Debts | 23 | The Counting Floor
A man of 58 with a neat moustache sets a copper on a desk. Every loose coin in the hall slides up against it.
He bought the debts of six towns after the salt flood. Their families still sleep under their own roofs. He wants the water leases too.
Speaks: He allows long pauses for sums.
Wants: He charges the dead interest for their own funerals every year. Lu has found two bills for one coffin. Every town could demand its dead back.
- "How many miles can you pay for today?"
- "Your mother always took the short road."
- "Keep the chair. We have all night."

# Audience
## Nalin asks {name} to witness a payment to Lu. Lu puts down two bills for his mother's coffin and asks which one the money closes. Nalin offers a share in the business for a single signature.
- Both bills carry the same nick from a broken stamp.
- The clerk has a drawer full of further copies and a horse outside.

# Ranks
## Weigher
a yellow cord round the waist
They certify a load.
Lu trusts {name} with a brass ounce.
## Road Factor
a knotted yellow belt
They buy a debt at the roadside.
Heni asks {name} to bid on her mother.
## Paymaster
a pair of brass pans on the coat
They can cancel a whole column.
Nalin lets {name} choose the first road.

# Masters
## Yara
The Porters' Walk | Way of Death | 17
She teaches a keeper to lead servants through a crowd.
Takes: Someone who learnt a porter's name.
Says: "Watch the last pair of feet."
Forbids: Making the dead run for sport.
Leaves: She takes back the file.
## Meren
The Pan | Way of Gravity | 15
He teaches how to ease a burden on a climb.
Takes: Whoever carried the heavy end.
Says: "Lift from underneath."
Forbids: Touching a scale during a sale.
Leaves: He lets the load settle.

# Tests
## The crooked load
Salt Lane | 3 | 2
Show why two equal sacks tip the beam.
- A boy pulls a cord.
- One sack leaks.
- Meren is practising.
- The beam is wet.
## A road paid twice
The Paid Shelf | 5 | 3
Recover a family's second payment.
- One receipt is a rubbing.
- The clerk has skipped town.
- The family split up.
- The porter came home twice.

# Turns
## Pack the salt
Salt Lane | 2 | Athletics
Fill two sacks evenly.
- They hang level on the first try.
- A seam bursts on the way up.

## Read the salt marks
The Paid Shelf | 3 | Investigation
Match each white thumb mark to the hand that paid the bill.
- Lu cancels a second charge before the family leaves.
- Two damp pages come away on the same thumb.
## Count a stride
The Mile Post | 2 | Perception
Watch a lame porter's feet and tell Heni how far he gets in ten steps.
- She shortens his last journey by a whole hill.
- A turn at the post throws the count out.

# Called to account
## The Reckoning | Factor Lu | he
Lu sets out one bead for each loss.
- fine: He docks twenty merit.
- pain: He presses a weight into the palm.
- work: He assigns a week on the road.
- shame: He reads the debt at supper.
- out: He cuts the yellow cord.

# Asks
## A light supper
The Lean Pot | 2 | 1
Find why the bowl of {master} comes up short.
- A cook takes a taste.
- The bowl has a thick base.
- The broth boils away.
## A mile of cord
The Mile Post | 3 | 2
Check a new measure for {master}.
- It stretches in rain.
- A knot hides a splice.
- The post has moved.

# Duties
## Count the beds
The Balance Inn | 2 | 1
Find a bed for an unpaid widow.
- A guest has taken two.
- A rope snaps.
- The widow owns the inn.
## Clear a file
The Porters' Walk | 4 | 2
Get the loaded dead through a funeral.
- The family knows one face.
- A bearer falls ill.
- The keeper is drunk.
## Recover the pay
The Counting Floor | 5 | 3
Catch a thief before the scales close.
- He wears the coins as armour.
- A guard wants half.
- The trail ends under Lu's seat.

# Trial
is: the disputed mile
words: mile|debt|porter|measure
begins: Heni shows {name} a cord and a bill with one mile left to pay.
dice: WORD
end: {host}, knots a yellow cord round the new weigher
## The Measure | dusk
A porter waits at the post beside his keeper.
Measure the road he walked against the creditor's cord.
- A knot slips.
- The creditor stands on the end.
+ A patch of familiar cloth marks the halfway point.
## The Settlement | night
A family waits with a bier.
Show Lu how much the road was worth.
- A clerk has rubbed out the price.
- The keeper demands a fee.
+ The family offers {name} a keepsake from home.

# Bouts
custom: no_qi
name: The Tipping Beam
hour: 18
host: Meren
comer: a salt porter
about: Force the far end of the beam into the water.
between: Meren takes the weight off sore feet

# Sale
name: The Final Payment
hour: 20
about: Families buy back pledged goods.

# Rooms
is: the weighing rooms
custom: Carry the tenant across the beam.
contest: Athletics
## Short Arm
1 | Way of Metal
Jori | A man of 30 with brass rings. | He shaves weights.
Loose brass gathers by the bed.
Its rule: Count the rings.
## High Load
3 | Way of Gravity
Aren | A woman of 38 in tight boots. | She fears heights.
The bed hangs over a shaft.
Its rule: Tie a safety rope.
## Long Rest
5 | Way of Death
Korin | A man of 45 in mourning. | He bought his own bill.
Grave qi seeps from the road.
Its rule: Take off the load.
## White Pan
8 | Way of Earth
Tesa | A woman of 56 in white. | She buries her wages.
Salt crusts the walls overnight.
Its rule: Break the crust at dawn.

# The first evening
## A girl wants {name} to buy a bill for a copper. The name is still blank.
- She needs supper.
- A stamp on the back binds the seller.

# The sect
## Someone has paid for the bed of {who} for life. They ask {name} to read the small hand below.
- Payment falls due on death.
- A grateful widow has left her room.

# Corners
- A clerk measures a limp.
- A woman kisses a brass weight.
- A porter goes home in his son's arms.
