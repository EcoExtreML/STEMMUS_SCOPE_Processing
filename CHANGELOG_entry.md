### Added:

- Soil groups: if the soil layers file (`soil_layers_thickness`, copied to `InputPath`) has a column `SoilGroup`
  (soil group 1..N of each layer), `soil_parameters.mat` gets one value per group instead of 6. Each group takes
  the global soil data at the default depth (0, 5, 30, 60, 100, 200 cm) nearest to the thickness-weighted mean
  depth of its layers; `Ks0` and `theta_s0` stay at 0 cm. `soil_init.mat` then also gets `InitX`, `InitT` and
  `InitDepth`: one initial value per group (the ERA5-Land level at the group's depth); `InitX0`-`InitX6` are still
  written. Without the column nothing changes.
