# TODO

Steps in progress only. Completed work lives in the git history and
the action log; anything not yet actionable goes to the issue
tracker.

1. Rebuild the preheat optimizer on top of the test environment
   (the optimizer phases were lost in an environment reset; the
   current tree is the verified simulator): lead-time computation
   validated against building_sim scenarios in accelerated time,
   then the Home Assistant integration.
2. Decide the condensation question: keep the documented
   out-of-scope (RH can exceed 100 % in cold unheated volumes) or
   open a spec change for a condensation sink; file as an issue if
   wanted.
