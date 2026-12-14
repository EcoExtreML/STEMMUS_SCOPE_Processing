"""Module for the soil data IO of PyStemmusScope."""
from __future__ import annotations
from collections.abc import Iterable
from pathlib import Path
from PyStemmusScope import _numpy_compat  # noqa: F401  (before hdf5storage; NumPy 2)
import hdf5storage
import numpy as np
import xarray as xr
from . import utils
from . import variable_conversion as vc

# Default soil layers of STEMMUS-SCOPE: depths (cm) read from the Schaap data, and the levels (0-7) of the lambda and
# soil composition files that belong to them.
DEFAULT_SCHAAP_DEPTHS = [0, 5, 30, 60, 100, 200]
DEFAULT_DEPTH_INDICES = [0, 2, 4, 5, 6, 7]


def _open_multifile_datasets(
    paths: Iterable[Path],
    lat: float,
    lon: float,
    lat_key: str = "lat",
    lon_key: str = "lon",
) -> xr.Dataset:
    """Open mfdatasets, and select location before merging.

    Open multifile netCDF files, and selects the lat & lon
    before merging them by coordinates. xarray's open_mfdataset does not support this
    type of functionality.

    Args:
        paths: Iterable containing the paths to the netCDF files
        lat: Latitude of the site of interest (in degrees North)
        lon: Longitude of the site of interest (in degrees East)
        lat_key: Variable name corresponding to the latitude.
        lon_key: Variable name corresponding to the longitude.

    Returns:
        Dataset containing the merged data for a single location in space.
    """
    datasets: list[xr.Dataset] = []
    for file in paths:
        ds = xr.open_dataset(file)
        #  Drop attributes to avoid combine conflicts
        ds.attrs = ""  # type: ignore
        datasets.append(ds.sel({lat_key: lat, lon_key: lon}, method="nearest"))
    return xr.combine_by_coords(datasets)  # type: ignore


def _read_lambda_coef(
    lambda_directory: Path, lat: float, lon: float, depth_indices: list[int]
) -> dict:
    """Read the lambda coefficient files and return the data in a dict.

    Args:
        lambda_directory: Path to the directory which contains the lambda data.
        lat: Latitude of the site of interest (in degrees North)
        lon: Longitude of the site of interest (in degrees East)
        depth_indices: List of which indices (0 - 7) should be selected from the
            lambda variable dataset.

    Returns:
        dict: Dictionary containing the lambda coefficient data.
    """
    if not np.all([d in range(8) for d in depth_indices]):
        raise ValueError("Incorrect depth indices provided. Indices range from 0 to 7")

    lambda_files = sorted(lambda_directory.glob("lambda_l*.nc"))

    ds = _open_multifile_datasets(lambda_files, lat, lon)

    # which depth indices the STEMMUS_SCOPE model expects
    ds = ds.sortby("depth")  # make sure that the depths are sorted in increasing order
    coef_lambda = ds["lambda"].isel(depth=depth_indices).values

    return {"Coef_Lamda": coef_lambda}


def _read_soil_composition(
    soil_data_path: Path, lat: float, lon: float, depth_indices: list[int]
) -> dict:
    """Read the soil composition files and return them in a dict.

    Args:
        soil_data_path: Path to the directory which contains the soil data.
        lat: Latitude of the site of interest (in degrees North)
        lon: Longitude of the site of interest (in degrees East)
        depth_indices: List of which indices (0 - 7) should be selected from the
            soil composition dataset.

    Returns:
        Dictionary containing the soil composition data.
    """
    soil_comp_fnames = [
        "CLAY1.nc",
        "CLAY2.nc",
        "OC1.nc",
        "OC2.nc",
        "SAND1.nc",
        "SAND2.nc",
        "SILT1.nc",
        "SILT2.nc",
    ]

    soil_comp_paths = [soil_data_path / fname for fname in soil_comp_fnames]

    ds = _open_multifile_datasets(soil_comp_paths, lat, lon)

    if not np.all([d in range(8) for d in depth_indices]):
        raise ValueError("Incorrect depth indices provided. Indices range from 0 to 7")

    ds = ds.sortby("depth")  # make sure that the depths are sorted in increasing order
    ds = ds.isel(depth=depth_indices)

    clay_fraction = ds["CLAY"].values / 100  # convert % to fraction
    sand_fraction = ds["SAND"].values / 100  # convert % to fraction
    organic_fraction = ds["OC"].values / 10000  # convert from 1/100th % to fraction.

    return {"FOC": clay_fraction, "FOS": sand_fraction, "MSOC": organic_fraction}


def _read_hydraulic_parameters(
    soil_data_path: Path, lat: float, lon: float, depths: list[int]
) -> dict:
    """Read the soil hydraulic parameters from the Schaap dataset and return a dict.

    Args:
        soil_data_path: Path to the directory which contains the soil data.
        lat: Latitude of the site of interest (in degrees North)
        lon: Longitude of the site of interest (in degrees East)
        depths: List of depths which should be selected from the dataset. The
            valid depths are: 0, 5, 15, 30, 60, 100 and 200 cm.

    Returns:
        dict: Dictionary containing the hydraulic parameters.
    """
    ptf_files = sorted((soil_data_path / "Schaap").glob("PTF_*.nc"))
    ds = _open_multifile_datasets(
        ptf_files, lat, lon, lat_key="latitude", lon_key="longitude"
    )

    valid_depths = [0, 5, 15, 30, 60, 100, 200]
    if not np.all([d in valid_depths for d in depths]):
        raise ValueError(
            "Incorrect depth value(s) provided. Available depths are" f"{valid_depths}"
        )

    schaap_vars = ["alpha", "Ks", "thetas", "thetar", "n"]
    schaap_data = {key: np.zeros(len(depths)) for key in schaap_vars}

    for i, depth in enumerate(depths):
        for var in schaap_vars:
            schaap_data[var][i] = ds[f"{var}_{depth}cm"]

    fieldmc = vc.field_moisture_content(
        schaap_data["thetar"],
        schaap_data["thetas"],
        schaap_data["alpha"],
        schaap_data["n"],
    )

    return {
        "SaturatedMC": schaap_data["thetas"],
        "ResidualMC": schaap_data["thetar"],
        "Coefficient_n": schaap_data["n"],
        "Coefficient_Alpha": schaap_data["alpha"],
        "porosity": schaap_data["thetas"],
        "Ks0": schaap_data["Ks"][0],
        "SaturatedK": schaap_data["Ks"] / (24 * 3600),  # convert 1/day -> 1/s
        "fieldMC": fieldmc,
        "theta_s0": schaap_data["thetas"][0],
    }


def _read_surface_data(soil_data_path: Path, lat: float, lon: float) -> dict:
    """Read the fmax variable from the surface dataset and return it in a dict.

    Args:
        soil_data_path: Path to the directory which contains the surface data.
        lat: Latitude of the site of interest (in degrees North)
        lon: Longitude of the site of interest (in degrees East)

    Returns:
        dict: Dictionary containing the `fmax` value (maximum fractional saturated area)
    """
    ds = xr.open_dataset(soil_data_path / "surfdata.nc")
    lat, lon = utils.convert_to_lsm_coordinates(lat, lon)
    ds = ds.sel(lsmlat=lat, lsmlon=lon)

    fmax = ds["FMAX"].values

    return {"fmax": fmax}


def _soil_group_depths(layers_file: Path) -> list[float] | None:
    """Representative depth (cm) of each soil group of a soil layers file.

    The soil layers file (input_soilLayThick.csv) may have a column SoilGroup: the soil group (1, 2, ..., N) of each
    layer. STEMMUS-SCOPE then gives every layer the soil parameters of its group, so soil_parameters.mat needs one
    value per group. The representative depth of a group is the thickness-weighted mean depth of its layers. A group
    number without layers takes the depth of the group before it.

    Args:
        layers_file: Path to the soil layers file (columns: NL, layer thickness in cm, rooting depth, ...).

    Returns:
        The depth of each group (cm), or None if the file has no SoilGroup column (or an empty one).
    """
    lines = [ln.strip() for ln in Path(layers_file).read_text().splitlines() if ln.strip()]
    names = [n.strip().lower() for n in lines[0].split(",")]
    col = next((i for i, n in enumerate(names) if n.startswith("soilgroup")), None)
    if col is None:
        return None
    thick, groups = [], []
    for ln in lines[1:]:
        parts = [x.strip() for x in ln.split(",")]
        thick.append(float(parts[1]))
        groups.append(float(parts[col]) if col < len(parts) and parts[col] else 0.0)
    groups_arr = np.array(groups)
    if not np.any(groups_arr > 0):
        return None
    if np.any(groups_arr < 1) or np.any(groups_arr != np.round(groups_arr)):
        raise ValueError(f"{layers_file}: SoilGroup must be a whole number >= 1 in every layer (or empty in all)")
    dz = np.array(thick)
    mid = np.cumsum(dz) - dz / 2
    depths: list[float] = []
    for g in range(1, int(groups_arr.max()) + 1):
        sel = groups_arr == g
        depths.append(float(np.sum(mid[sel] * dz[sel]) / np.sum(dz[sel])) if sel.any()
                      else (depths[-1] if depths else 0.0))
    return depths


def _config_group_depths(config: dict) -> list[float] | None:
    """Depth (cm) of each soil group of the soil layers file of the configuration, or None without soil groups.

    The file is the copy in InputPath (made by create_io_dir), else the path of `soil_layers_thickness`.
    """
    if not config.get("soil_layers_thickness"):
        return None
    layers_file = Path(config["InputPath"]) / Path(config["soil_layers_thickness"]).name
    if not layers_file.is_file():
        layers_file = Path(config["soil_layers_thickness"])
    return _soil_group_depths(layers_file) if layers_file.is_file() else None


def _depths_for_groups(group_depths: list[float] | None) -> tuple[list[int], list[int]]:
    """Schaap depths and lambda / composition levels: the defaults, or per soil group the nearest default depth.

    Args:
        group_depths: Representative depth (cm) of each soil group, or None for the default soil layers.

    Returns:
        Schaap depths (cm) and depth indices (0-7), one per soil layer or soil group.
    """
    if group_depths is None:
        return list(DEFAULT_SCHAAP_DEPTHS), list(DEFAULT_DEPTH_INDICES)
    ref = np.array(DEFAULT_SCHAAP_DEPTHS, dtype=float)
    k = [int(np.argmin(np.abs(ref - d))) for d in group_depths]   # ties: the shallower depth
    return [DEFAULT_SCHAAP_DEPTHS[i] for i in k], [DEFAULT_DEPTH_INDICES[i] for i in k]


def _collect_soil_data(
    soil_data_path: Path, lat: float, lon: float, group_depths: list[float] | None = None
) -> dict:
    """Call and merge all individual data collectors into a single write-ready dict.

    Args:
        soil_data_path: Path to the directory which contains the soil data.
        lat: Latitude of the site of interest (in degrees North)
        lon: Longitude of the site of interest (in degrees East)
        group_depths: Representative depth (cm) of each soil group (SoilGroup column of the soil layers file), or
            None for the default soil layers (6 values per parameter).

    Returns:
        dict: Dictionary containing all the processed soil property data.
    """
    lambda_directory = soil_data_path / "lambda"

    schaap_depths, depth_indices = _depths_for_groups(group_depths)

    matfiledata = _read_lambda_coef(lambda_directory, lat, lon, depth_indices)
    matfiledata.update(
        _read_hydraulic_parameters(soil_data_path, lat, lon, schaap_depths)
    )
    if schaap_depths[0] != 0:  # surface values (Ks0, theta_s0) always at 0 cm, also with soil groups
        surface = _read_hydraulic_parameters(soil_data_path, lat, lon, [0])
        matfiledata["Ks0"], matfiledata["theta_s0"] = surface["Ks0"], surface["theta_s0"]
    matfiledata.update(_read_soil_composition(soil_data_path, lat, lon, depth_indices))
    matfiledata.update(_read_surface_data(soil_data_path, lat, lon))

    return matfiledata


def _retrieve_latlon(file: Path) -> tuple[float, float]:
    """Retrieve the latitude and longitude coordinates from the dataset file.

    Args:
        file: Full path to the netCDF file containing the site latitude and longitude.

    Returns:
        The latitude and longitude values. Latitude in degrees N,
            longitude in degrees E.
    """
    ds = xr.open_dataset(file)
    # one value each (float): 1-element arrays fail in the soil readers with numpy >= 2.4
    lon = float(ds.longitude.values.flatten()[0])
    lat = float(ds.latitude.values.flatten()[0])
    return lat, lon


def prepare_soil_data(config: dict) -> None:
    """Prepare the soil input data for the STEMMUS_SCOPE model.

    The data for the input location is parsed, and written to a file that can be easily
    read in by Matlab.

    Args:
        config: The PyStemmusScope configuration dictionary.
    """
    loc, fmt = utils.check_location_fmt(config["Location"])

    if fmt == "site":
        forcing_file = utils.get_forcing_file(config)
        # Data missing at ID-Pag site. See github.com/EcoExtreML/STEMMUS_SCOPE/issues/77
        if config["Location"].startswith("ID"):
            lat, lon = -1.0, 112.0
        else:
            lat, lon = _retrieve_latlon(forcing_file)

    elif fmt == "latlon":
        lat = loc[0]  # type: ignore
        lon = loc[1]  # type: ignore
    else:
        raise NotImplementedError

    # soil groups (column SoilGroup of the soil layers file): one value per group
    matfiledata = _collect_soil_data(
        Path(config["SoilPropertyPath"]), lat, lon, _config_group_depths(config)
    )

    hdf5storage.savemat(
        Path(config["InputPath"]) / "soil_parameters.mat",
        mdict=matfiledata,
        appendmat=False,
    )
    utils.remove_dates_from_header(Path(config["InputPath"]) / "soil_parameters.mat")


def prepare_soil_init(config: dict) -> None:
    """Prepare the soil inital conditions data for the STEMMUS_SCOPE model.

    The data for the input location is parsed, and written to a file that can be easily
    read in by Matlab.

    Args:
        config: The PyStemmusScope configuration dictionary.
    """
    loc, fmt = utils.check_location_fmt(config["Location"])

    if fmt == "site":
        matfiledata = _read_soil_initial_conditions_plumber2(
            soil_init_path=Path(config["InitialConditionPath"]),
            sitename=loc,  # type: ignore
        )
    elif fmt == "latlon":
        matfiledata = _read_soil_initial_conditions_global(
            soil_init_path=Path(config["InitialConditionPath"]),
            lat=loc[0],  # type: ignore
            lon=loc[1],  # type: ignore
            start_time=config["StartTime"],
        )
    else:
        raise NotImplementedError

    # soil groups (column SoilGroup of the soil layers file): also one initial value per group
    group_depths = _config_group_depths(config)
    if group_depths is not None:
        matfiledata.update(_group_initial_values(matfiledata, group_depths))

    hdf5storage.savemat(
        Path(config["InputPath"]) / "soil_init.mat",
        mdict=matfiledata,
        appendmat=False,
    )
    utils.remove_dates_from_header(Path(config["InputPath"]) / "soil_init.mat")


# ERA5-Land soil levels 1-4 (cm): 0-7, 7-28, 28-100, 100-289; deeper takes level 4
ERA5_LEVEL_BOTTOMS = [7, 28, 100]


def _group_initial_values(matfiledata: dict, group_depths: list[float]) -> dict:
    """Initial soil moisture and temperature per soil group: the ERA5-Land level at the depth of each group.

    Args:
        matfiledata: The initial values of the default layers (InitX1-InitX4 and InitT1-InitT4 are ERA5-Land
            levels 1-4).
        group_depths: Representative depth (cm) of each soil group (as for the soil parameters).

    Returns:
        InitX, InitT and InitDepth (cm), one value per soil group. STEMMUS-SCOPE uses them instead of
            InitX1-InitX6 / InitT1-InitT6 when the soil layers file has a SoilGroup column.
    """
    levels = [int(np.searchsorted(ERA5_LEVEL_BOTTOMS, d, side="right")) + 1 for d in group_depths]
    return {
        "InitX": np.array([matfiledata[f"InitX{k}"] for k in levels], dtype=float),
        "InitT": np.array([matfiledata[f"InitT{k}"] for k in levels], dtype=float),
        "InitDepth": np.array(group_depths, dtype=float),
    }


def _extract_soil_initial_variables(soil_init_ds: xr.Dataset):
    """Extract the soil intial variables from the soil init dataset.

    Args:
        soil_init_ds: Dataset containing the following era5-land variables;
            skin_temperature,
            soil_temperature_level_1, soil_temperature_level_2,
            soil_temperature_level_3, soil_temperature_level_4,
            volumetric_soil_water_layer_1, volumetric_soil_water_layer_2,
            volumetric_soil_water_layer_3, volumetric_soil_water_layer_4

    Returns:
        Dictionary containing the STEMMUS_SCOPE variable names (keys) and their intial
            soil condition values.
    """
    return {
        "Tss": _scalar(soil_init_ds["skt"]) - 273.15,
        "InitT0": _scalar(soil_init_ds["skt"]) - 273.15,
        "InitT1": _scalar(soil_init_ds["stl1"]) - 273.15,
        "InitT2": _scalar(soil_init_ds["stl2"]) - 273.15,
        "InitT3": _scalar(soil_init_ds["stl3"]) - 273.15,
        "InitT4": _scalar(soil_init_ds["stl4"]) - 273.15,
        "InitT5": _scalar(soil_init_ds["stl4"]) - 273.15,
        "InitT6": _scalar(soil_init_ds["stl4"]) - 273.15,
        "InitX0": _scalar(soil_init_ds["swvl1"]),
        "InitX1": _scalar(soil_init_ds["swvl1"]),
        "InitX2": _scalar(soil_init_ds["swvl2"]),
        "InitX3": _scalar(soil_init_ds["swvl3"]),
        "InitX4": _scalar(soil_init_ds["swvl4"]),
        "InitX5": _scalar(soil_init_ds["swvl4"]),
        "InitX6": _scalar(soil_init_ds["swvl4"]),
        "BtmX": _scalar(soil_init_ds["swvl4"]),
    }


def _scalar(da: xr.DataArray) -> float:
    """Single value of a DataArray as a float (float() of a 1-element array is deprecated in NumPy >= 1.25)."""
    return float(np.asarray(da.values).reshape(-1)[0])


def _read_soil_initial_conditions_plumber2(
    soil_init_path: Path,
    sitename: str,
) -> dict[str, float]:
    ds = xr.open_mfdataset(str(soil_init_path / f"{sitename}*.nc"))
    ds = ds.squeeze()  # Remove lat, lon, time dims.
    ds.compute()

    return _extract_soil_initial_variables(ds)


def _read_soil_initial_conditions_global(
    soil_init_path: Path,
    lat: float,
    lon: float,
    start_time: np.datetime64,
) -> dict[str, float]:
    """Read soil initial conditions from era5-land data.

    Args:
        soil_init_path (Path): Path to the global soil init data directory.
        lat (float): Latitude of the location of interest.
        lon (float): Longitude of the location of interest.
        start_time (np.datetime64): Start time of the model.

    Returns:
        Dictionary containing the STEMMUS_SCOPE variable names (keys) and their intial
            soil condition values.
    """
    ds = xr.open_mfdataset(str(soil_init_path / "*.nc"))
    ds = ds.sel(latitude=lat, longitude=lon, method="nearest")
    ds = ds.sel(time=start_time, method="nearest")
    ds.compute()

    return _extract_soil_initial_variables(ds)
