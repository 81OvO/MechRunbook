function samples = run_cart_axis(installation,work,library)
% Explicit vendor run. Use a fresh, licensed Windows MATLAB process.
% Pass absolute paths. Work must contain only the reviewed cart_axis.adm.
here = fileparts(mfilename('fullpath'));
config = fullfile(here,'config.json');
bridge = fullfile(here,'..','..','..','native','controls');
installation = char(installation);
work = char(work);
library = char(library);
assert(strcmp(computer('arch'),'win64') && isfile(library) && isfolder(installation));
assert(isfile(fullfile(work,'cart_axis.adm')));
model = 'mrCartAxisDemo';
assert(~bdIsLoaded(model),'Use a new MATLAB process.');
previousDir = pwd;
previousPath = path;
oldBin = getenv('PATH');
oldSolver = getenv('MSC_CONTROLS_SOLVER_SELECT');
restore = onCleanup(@restoreEnvironment);
addpath(bridge);
setenv('MSC_CONTROLS_SOLVER_SELECT','CXX');
setenv('PATH',strjoin({fullfile(installation,'win64'), ...
    fullfile(installation,'controls','win64'), oldBin},pathsep));
NET.addAssembly(library);
cfg = MechRunbook.Controls.Definition.Load(config);
assert(cfg.InputCount == 1 && cfg.OutputCount == 2);
dt = double(cfg.Interval);
finish = dt * double(cfg.Steps);
load_system('simulink');
new_system(model);
discard = onCleanup(@() close_system(model,0));
set_param(model,'SolverType','Fixed-step','Solver','FixedStepDiscrete', ...
    'FixedStep',sprintf('%.17g',dt),'StartTime','0','StopTime',sprintf('%.17g',finish), ...
    'SimulationMode','normal','SaveTime','on','TimeSaveName','tgrid','ReturnWorkspaceOutputs','on');
add_block('simulink/Sources/Step',[model '/Force'], ...
    'Time',sprintf('%.17g',10*dt),'Before','0','After','6','SampleTime',sprintf('%.17g',dt));
% Use literal path parameters. Embedded quotes are doubled for MATLAB.
literal = @(s) ['''' strrep(s,'''','''''') ''''];
args = strjoin({literal(config),literal(installation),literal(work)},',');
plantBlock = [model '/Plant'];
add_block('built-in/M-S-Function',plantBlock);
props = get_param(plantBlock,'ObjectParameters');
if isfield(props,'MSFcnName')
    entry = 'MSFcnName';
else
    entry = 'FunctionName';
end
set_param(plantBlock,entry,'mr_adams_aei','Parameters',args);
add_block('simulink/Sinks/To Workspace',[model '/Observe'], ...
    'VariableName','measurement','SaveFormat','Array','MaxDataPoints','inf');
add_line(model,'Force/1','Plant/1');
add_line(model,'Plant/1','Observe/1');
cd(work);
out = sim(model);
samples = [out.tgrid(:) out.measurement];
ticks = (0:double(cfg.Steps))';
assert(isequal(size(samples),[numel(ticks) 3]) && all(isfinite(samples(:))));
assert(max(abs(samples(:,1)-ticks*dt)) < dt*1e-7);
assert(max(abs(samples(:,3)-6*(ticks>=10))) < 1e-7,'Unexpected load feedback.');
assert(isfile(fullfile(work,'cart_axis.msg')),'Solver MSG missing. Run remains unverified.');

    function restoreEnvironment()
        cd(previousDir);
        path(previousPath);
        setenv('PATH',oldBin);
        setenv('MSC_CONTROLS_SOLVER_SELECT',oldSolver);
    end
end
