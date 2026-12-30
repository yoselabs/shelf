module.exports = {
  forbidden: [
    {
      name: "no-circular",
      severity: "error",
      comment: "A cycle between files makes neither testable alone.",
      from: { path: "^[^/]+/src/" },
      to: { circular: true },
    },
    {
      name: "no-orphans",
      severity: "error",
      comment: "A file nothing imports and that imports nothing is dead.",
      from: {
        orphan: true,
      },
      to: {},
    },
    {
      name: "contract-is-a-leaf",
      severity: "error",
      comment: "The contract is the shapes the server and the cubes share; it depends on no cube and no framework.",
      from: { path: "^contract/" },
      to: { path: "^(?!contract/|node_modules/)[^/]+/" },
    },
    {
      name: "cubes-do-not-reach-up",
      severity: "error",
      comment: "A cube never imports the shell.",
      from: { path: "^(?!factory/|node_modules/)[^/]+/" },
      to: { path: "^factory/" },
    },
    {
      name: "cubes-have-no-framework",
      severity: "error",
      comment: "Cubes are plain TypeScript over the DOM: React and Base UI live in the shell only.",
      from: { path: "^(?!factory/|node_modules/)[^/]+/" },
      to: { path: "node_modules/(react|react-dom|@base-ui)/" },
    },
    {
      name: "cube-edges",
      severity: "error",
      comment:
        "A cube depends on the contract, and the briefing and timeline cubes on the ones they are built from (hold, briefing, transcript, status).",
      from: { path: "^(?!contract/|factory/|briefing/|timeline/|capacity/|stages/|compare/|landing/)([^/]+)/" },
      to: { path: "^(?!contract/|factory/|node_modules/|$1/)[^/]+/" },
    },
  ],
  options: {
    tsConfig: { fileName: "tsconfig.json" },
    tsPreCompilationDeps: true,
    enhancedResolveOptions: { exportsFields: ["exports"], conditionNames: ["types", "import", "default"] },
  },
};
