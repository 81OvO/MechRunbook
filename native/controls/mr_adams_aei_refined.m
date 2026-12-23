function mr_adams_aei_refined(block)
% Level-2 MATLAB S-function for one discrete Adams plant in normal mode.
% Dialog arguments are config, installation, work, and edge divisions.
block.NumDialogPrms = 4;
block.DialogPrmsTunable = {'Nontunable','Nontunable','Nontunable','Nontunable'};
spec = MechRunbook.Controls.Definition.Load(char(block.DialogPrm(1).Data));
block.NumInputPorts = 1;
block.NumOutputPorts = 1;
block.SetPreCompInpPortInfoToDynamic;
block.SetPreCompOutPortInfoToDynamic;
block.InputPort(1).Dimensions = double(spec.InputCount);
block.OutputPort(1).Dimensions = double(spec.OutputCount);
block.InputPort(1).DatatypeID = 0;
block.OutputPort(1).DatatypeID = 0;
block.InputPort(1).Complexity = 'Real';
block.OutputPort(1).Complexity = 'Real';
block.InputPort(1).DirectFeedthrough = true;
block.SampleTimes = [double(spec.Interval) 0];
block.SimStateCompliance = 'DisallowSimState';
plant = [];
block.RegBlockMethod('Start', @connect);
block.RegBlockMethod('Outputs', @exchange);
block.RegBlockMethod('Terminate', @disconnect);

    function connect(b)
        root = char(b.DialogPrm(2).Data);
        work = char(b.DialogPrm(3).Data);
        edgeDivisions = b.DialogPrm(4).Data;
        validateattributes(edgeDivisions,{'numeric'}, ...
            {'scalar','real','finite','nonsparse','integer','>=',2,'<=',1024},mfilename,'edgeDivisions',4);
        plant = MechRunbook.Controls.Session.OpenRefined(spec,root,work,int32(edgeDivisions));
    end

    function exchange(b)
        try
            values = b.InputPort(1).Data;
            u = NET.createArray('System.Double',numel(values));
            for k = 1:numel(values)
                u(k) = values(k);
            end
            % Return the unmodified displacement and force for this macro step.
            y = double(plant.Sample(double(b.CurrentTime),u));
            b.OutputPort(1).Data = y(:);
        catch problem
            try
                disconnect(b);
            catch secondary
                problem = addCause(problem,secondary);
            end
            rethrow(problem);
        end
    end

    function disconnect(~)
        if ~isempty(plant)
            current = plant;
            plant = [];
            current.Dispose();
        end
    end
end
