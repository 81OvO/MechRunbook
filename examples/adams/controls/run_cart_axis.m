function samples = run_cart_axis(installation,work,library,edgeDivisions,releaseTime)
% Three inputs retain the original exchange. A fourth enables edge refinement.
% The optional fifth input releases the 6 N command at a grid time in seconds.
% Explicit vendor run. Use a fresh, licensed Windows MATLAB process.
% Pass absolute paths. Work must contain only the reviewed cart_axis.adm.
narginchk(3,5);
refined = nargin >= 4;
pulse = nargin == 5;
if refined
    validateattributes(edgeDivisions,{'numeric'}, ...
        {'scalar','real','finite','nonsparse','integer','>=',2,'<=',1024},mfilename,'edgeDivisions',4);
end
if pulse
    validateattributes(releaseTime,{'numeric'}, ...
        {'scalar','real','finite','nonsparse','>',0.020,'<=',0.100},mfilename,'releaseTime',5);
end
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
restore = onCleanup(@() restoreEnvironment(previousDir,previousPath,oldBin,oldSolver));
addpath(bridge);
setenv('MSC_CONTROLS_SOLVER_SELECT','CXX');
setenv('PATH',strjoin({fullfile(installation,'win64'), ...
    fullfile(installation,'controls','win64'), oldBin},pathsep));
NET.addAssembly(library);
cfg = MechRunbook.Controls.Definition.Load(config);
assert(cfg.InputCount == 1 && cfg.OutputCount == 2);
dt = double(cfg.Interval);
% Physical event times are independent of the configured communication interval.
loadTick = gridTick(0.020,dt);
lastTick = gridTick(0.100,dt);
assert(lastTick == double(cfg.Steps),'Set step_s and steps to span exactly 100 ms.');
finish = lastTick * dt;
if pulse
    releaseTick = gridTick(double(releaseTime),dt);
    assert(releaseTick > loadTick && releaseTick <= lastTick,'Release must follow loading.');
end
load_system('simulink');
new_system(model);
discard = onCleanup(@() close_system(model,0));
set_param(model,'SolverType','Fixed-step','Solver','FixedStepDiscrete', ...
    'FixedStep',sprintf('%.17g',dt),'StartTime','0','StopTime',sprintf('%.17g',finish), ...
    'SimulationMode','normal','SaveTime','on','TimeSaveName','tgrid','ReturnWorkspaceOutputs','on');
add_block('simulink/Sources/Step',[model '/Force'], ...
    'Time',sprintf('%.17g',loadTick*dt),'Before','0','After','6','SampleTime',sprintf('%.17g',dt));
drive = 'Force/1';
if pulse
    add_block('simulink/Sources/Step',[model '/Release'], ...
        'Time',sprintf('%.17g',releaseTick*dt),'Before','0','After','6','SampleTime',sprintf('%.17g',dt));
    add_block('simulink/Math Operations/Sum',[model '/Pulse'],'Inputs','+-');
    add_line(model,'Force/1','Pulse/1');
    add_line(model,'Release/1','Pulse/2');
    drive = 'Pulse/1';
end
% Use literal path parameters. Embedded quotes are doubled for MATLAB.
literal = @(s) ['''' strrep(s,'''','''''') ''''];
args = strjoin({literal(config),literal(installation),literal(work)},',');
functionName = 'mr_adams_aei';
if refined
    functionName = 'mr_adams_aei_refined';
    args = [args ',' sprintf('%d',int32(edgeDivisions))];
end
plantBlock = [model '/Plant'];
add_block('built-in/M-S-Function',plantBlock);
props = get_param(plantBlock,'ObjectParameters');
if isfield(props,'MSFcnName')
    entry = 'MSFcnName';
else
    entry = 'FunctionName';
end
set_param(plantBlock,entry,functionName,'Parameters',args);
add_block('simulink/Sinks/To Workspace',[model '/Observe'], ...
    'VariableName','measurement','SaveFormat','Array','MaxDataPoints','inf');
add_line(model,drive,'Plant/1');
add_line(model,'Plant/1','Observe/1');
cd(work);
out = sim(model);
samples = [out.tgrid(:) out.measurement];
ticks = (0:double(cfg.Steps))';
assert(isequal(size(samples),[numel(ticks) 3]) && all(isfinite(samples(:))));
assert(max(abs(samples(:,1)-ticks*dt)) < dt*1e-7);
% Compare the command with the returned force. Never synthesize or shift output.
loaded = ticks >= loadTick;
if pulse
    loaded = loaded & ticks < releaseTick;
end
assert(max(abs(samples(:,3)-6*double(loaded))) < 1e-7,'Unexpected load feedback.');
assert(isfile(fullfile(work,'cart_axis.msg')),'Solver MSG missing. Run remains unverified.');
end

function tick = gridTick(seconds,dt)
    phase = seconds / dt;
    tick = round(phase);
    assert(isfinite(phase) && tick >= 1 && abs(phase-tick) <= 16*eps(max(1,phase)), ...
        'The specified event time must fall on the configured communication grid.');
end

function restoreEnvironment(previousDir,previousPath,oldBin,oldSolver)
    cd(previousDir);
    path(previousPath);
    setenv('PATH',oldBin);
    setenv('MSC_CONTROLS_SOLVER_SELECT',oldSolver);
end
