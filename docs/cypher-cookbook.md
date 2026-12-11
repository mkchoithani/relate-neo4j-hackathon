# Cypher cookbook

Run any of these with `blast query "<cypher>"`, the MCP `read_cypher` tool, or directly from
Python:

```python
import relate
db = relate.connect(".blast/graph.rl", read_only=True)
for row in db.execute("MATCH (t:Test) RETURN count(t) AS tests"):
    print(row["tests"])
```

The output samples below come from `examples/shop`.

## Which modules does everyone import?

```cypher
MATCH (m:Module)-[:IMPORTS]->(d:Module)
RETURN d.id AS module, count(m) AS imported_by
ORDER BY imported_by DESC LIMIT 5
```

```
shop.money     6
shop.cart      3
shop.tax       2
```

## Which tests reach this function?

```cypher
MATCH (t:Test)-[:CALLS*1..6]->(f:Function {id: 'shop.money.apply_rate'})
RETURN DISTINCT t.id AS test
```

## Show the call chain from a test down to a side effect

```cypher
MATCH p = (t:Test)-[:CALLS*]->(f:Function {name: 'charge_card'})
RETURN [n IN nodes(p) | n.name] AS chain
```

```
["test_checkout_receipt", "checkout", "charge_card"]
```

## Coupling between modules (calls that cross a module boundary)

```cypher
MATCH (a:Module)-[:DEFINES|HAS_METHOD*1..2]->(f:Function)-[:CALLS]->(g:Function)
WHERE g.module <> a.id
RETURN a.id AS from, g.module AS to, count(*) AS calls
ORDER BY calls DESC LIMIT 10
```

## Size of each module

```cypher
MATCH (f:Function) WHERE NOT f.is_test
RETURN f.module AS module, sum(f.loc) AS loc, count(*) AS functions
ORDER BY loc DESC
```

## Audit the guesses

```cypher
MATCH (f:Function)-[r:CALLS]->(g)
WHERE r.how IN ['attr-unique', 'name-unique']
RETURN f.id AS caller, g.id AS callee, r.how AS how, r.line AS line
```

## How each call was resolved

```cypher
MATCH ()-[r:CALLS]->() RETURN r.how AS how, count(*) AS n ORDER BY n DESC
```

## Subclasses that override a parent method

```cypher
MATCH (c:Class)-[:INHERITS]->(p:Class),
      (c)-[:HAS_METHOD]->(m:Function), (p)-[:HAS_METHOD]->(pm:Function)
WHERE m.name = pm.name AND NOT m.name STARTS WITH '__'
RETURN c.id AS subclass, m.name AS overrides, p.id AS parent
```

## Functions most similar to a description (vector)

`graph.embed()` produces the query vector. From Python:

```python
from blastradius import graph
db = graph.open_db(".blast/graph.rl", read_only=True)
db.execute("""
  MATCH (f:Function)
  RETURN f.id AS id,
         vector.similarity.cosine(f.emb, vector($v, 256, FLOAT32)) AS score
  ORDER BY score DESC LIMIT 5""", {"v": graph.embed("apply a percentage discount")})
```
