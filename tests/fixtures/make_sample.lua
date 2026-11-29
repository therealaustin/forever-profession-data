-- Makes tests/fixtures/sample.txt with Skillionaire's own encoder.
-- Run from a Skillionaire checkout: lua5.1 <path>/make_sample.lua > <path>/sample.txt
package.path = "./tests/?.lua;" .. package.path
local H = dofile("tests/harness.lua")
local ns = H.newAddon()
local U = ns.Util
local p = {
  v = 2,
  recipes = {
    [3275] = { id = 3275, prof = "firstaid", name = "Linen Bandage", product = 1251, productMin = 1, productMax = 1,
      reagents = { { 2589, 1 } }, skillUps = 1, learnAt = 1, yellow = 30, green = 45, grey = 60,
      sources = { { type = "trainer", npc = 5150, cost = 0 } } },
    [2963] = { id = 2963, prof = "tailoring", name = "Bolt of Linen Cloth", product = 2996, productMin = 1, productMax = 1,
      reagents = { { 2589, 2 } }, learnAt = 1, yellow = 25, green = 37, grey = 50, learnAtExact = true },
  },
  items = {
    [2589] = { id = 2589, vendorSell = 13 },
    [2320] = { id = 2320, vendorBuy = 10, vendorSell = 2, sources = { { type = "vendor", npc = 5154, cost = 10, note = "secret note" } } },
  },
  npcs = {
    [5150] = { id = 5150, name = "Nissa Firestone", role = "trainer", prof = "firstaid", mapID = 1455, x = 0.5413, y = 0.5872, faction = "Alliance" },
    [5154] = { id = 5154, name = "Poranna Snowbraid", role = "vendor", mapID = 1455, x = 0.6011, y = 0.3632, faction = "Alliance" },
  },
  trainers = {
    [5150] = { id = 5150, name = "Nissa Firestone", prof = "firstaid", mapID = 1455, x = 0.5413, y = 0.5872, faction = "Alliance",
      updated = 1764400000, services = { { name = "Linen Bandage", recipe = 3275, skill = 1, cost = 100 }, { name = "Heavy Linen Bandage", skill = 40, cost = 100 } } },
  },
  observations = { [3275] = { yellow = { 30, 44 } } },
}
local clean = ns.Share.Clean(p)
io.write(ns.Share.Encode(clean))
